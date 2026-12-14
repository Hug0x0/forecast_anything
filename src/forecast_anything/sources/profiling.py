"""Deterministic source interpretation and point-in-time ingestion (no LLM).

Mapping convention (all semantics must be explicitly resolved before ingest):

    {"event_time": "date", "available_at": "published", "value": "amount",
     "series_id": {"constant": "sales"}, "revision": "edition",
     "unit": {"constant": "count"}, "frequency": {"constant": "D"},
     "timezone": {"constant": "UTC"}, "calendar": {"constant": "gregorian"},
     "missing_values": {"constant": [""]}}

Observation roles map to a column name or {"constant": JSON scalar}. Frequency,
timezone (IANA), calendar (currently gregorian), and missing_values (an explicit
list of scalar sentinels) use constants. Missing sentinels apply only to value;
JSON null is a missing value only when declared in that list. Naive/date-only
timestamps use the declared zone; ambiguous/nonexistent local times fail.
No available_at, entity, revision, unit or cadence is synthesized. Proposals are
suggestions, never executable mappings. All source content remains untrusted.
HTTP records_path is a separate optional dotted path to an array of records.
Excel sheet and header_row are optional constants; see connectors/excel.py.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import re
import stat
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from ..connectors.http_json import (
    SecretResolver,
    sanitize_rows,
    sanitize_text,
    sensitive_key,
)
from ..connectors.public import public_assumptions
from ..contracts import (
    CsvPreview,
    DomainError,
    Observation,
    Snapshot,
    SourceField,
    SourceProfile,
    SourceSpec,
)
from ..temporal import freeze
from .calendar_days import (
    calendar_day_assumptions,
    is_daily,
    parse_timestamp,
    without_delay,
)
from .catalog import source_revision
from .reading import FILE_KINDS, parse_file_rows, read_rows, source_assumptions

_MAX_GUIDED_CSV_BYTES = 64 * 1024 * 1024
_MAX_GUIDED_CSV_ROWS = 100_000

_ROLES = tuple(Observation.model_fields)
_SEMANTICS = ("frequency", "timezone", "calendar", "missing_values")
_CANDIDATES = {
    "event_time": {"event_time", "date", "timestamp", "time"},
    "available_at": {"available_at", "published", "published_at"},
    "revision": {"revision", "edition"},
    "value": {"value", "amount"},
}


def _typed(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if value.strip() == "":
        return value
    try:
        number = float(value)
        if math.isfinite(number):
            return int(value) if value.lstrip("+-").isdigit() else number
    except ValueError:
        pass
    return value


def _is_missing(kind: str, value: Any, marker: Any) -> bool:
    if kind == "parquet" and type(value) in (int, float):
        # Console markers are text. Keep booleans distinct from 0 and 1.
        number = _typed(marker)
        return type(number) in (int, float) and value == number
    return type(value) is type(marker) and value == marker


def _data_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    try:
        datetime.fromisoformat(value)
        return "datetime"
    except (ValueError, TypeError):
        return "string"


def _constant(mapping: dict, role: str):
    value = mapping.get(role)
    if isinstance(value, dict) and set(value) == {"constant"}:
        return value["constant"]
    raise ValueError


def _profile(spec: SourceSpec, rows) -> SourceProfile:
    rows = tuple(
        {key: _typed(value) for key, value in row.items()} for row in rows[:100]
    )
    columns = sorted({key for row in rows for key in row})
    fields = {}
    for key in columns:
        values = [row.get(key) for row in rows]
        kinds = {_data_type(value) for value in values if value is not None}
        kind = (next(iter(kinds)) if len(kinds) == 1 else "mixed") if kinds else "null"
        if kinds == {"integer", "number"}:
            kind = "number"
        fields[key] = SourceField(
            data_type=kind, nullable=any(value is None for value in values)
        )
    unresolved, proposed = [], {}
    for role in _ROLES:
        value = spec.mapping.get(role)
        resolved = False
        column, _ = without_delay(role, value)
        if isinstance(column, str):
            resolved = column in fields and not sensitive_key(column)
        elif isinstance(value, dict) and set(value) == {"constant"}:
            constant = value["constant"]
            resolved = not isinstance(constant, (dict, list)) and (
                not isinstance(constant, str)
                or (bool(constant.strip()) and sanitize_text(constant) == constant)
            )
            if role != "value" and constant is None:
                resolved = False
        if resolved:
            proposed[role] = value
        else:
            unresolved.append(role)
            candidates = [
                key for key in columns if key.lower() in _CANDIDATES.get(role, set())
            ]
            if len(candidates) == 1:
                proposed[role] = candidates[0]
    for semantic in _SEMANTICS:
        try:
            constant = _constant(spec.mapping, semantic)
            if semantic == "missing_values":
                valid = isinstance(constant, list) and all(
                    not isinstance(value, (dict, list)) for value in constant
                )
            elif semantic == "timezone":
                ZoneInfo(constant)
                valid = True
            elif semantic == "calendar":
                valid = constant == "gregorian"
            elif semantic == "frequency":
                valid = isinstance(constant, str) and (
                    constant in {"D", "H"}
                    or re.fullmatch(r"[1-9][0-9]*[hd]", constant) is not None
                )
            else:
                valid = (
                    isinstance(constant, str)
                    and bool(constant.strip())
                    and sanitize_text(constant) == constant
                )
            if not valid:
                raise ValueError
            proposed[semantic] = {"constant": constant}
        except (ValueError, TypeError, ZoneInfoNotFoundError):
            unresolved.append(semantic)
    # An operational threshold is a declaration, never a statistic of samples.
    limit = spec.mapping.get("operational_limit")
    if isinstance(limit, dict) and set(limit) == {"constant"}:
        value = limit["constant"]
        if type(value) in (int, float) and math.isfinite(value):
            proposed["operational_limit"] = limit
        else:
            unresolved.append("operational_limit")
    return SourceProfile(
        source_id=spec.source_id,
        source_revision=source_revision(spec),
        fields=fields,
        proposed_mapping=proposed,
        unresolved=tuple(unresolved),
        assumptions=(
            "Column roles are proposals until explicitly mapped.",
            "Field types describe a sample of at most 100 rows.",
            *public_assumptions(spec),
        ),
        sample_rows=rows,
    )


def inspect_source(
    spec: SourceSpec, *, secret_resolver: SecretResolver | None = None
) -> SourceProfile:
    """Scan source credentials and expose at most 100 sanitized sample rows."""
    return _profile(spec, read_rows(spec, 100, secret_resolver))


def _read_guided_csv(location: str, kind: str = "csv") -> bytes:
    """Open each resolved path component without following replacement symlinks."""
    fd = None
    try:
        path = Path(location)
        parts = path.parts
        if not path.is_absolute() or any(part in {".", ".."} for part in parts):
            raise ValueError
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open("/", directory_flags)
        for part in parts[1:-1]:
            next_fd = os.open(part, directory_flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        file_fd = os.open(
            parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
        )
        try:
            if not stat.S_ISREG(os.fstat(file_fd).st_mode):
                raise ValueError
            with os.fdopen(file_fd, "rb") as stream:
                file_fd = None
                content = stream.read(_MAX_GUIDED_CSV_BYTES + 1)
        finally:
            if file_fd is not None:
                os.close(file_fd)
        if len(content) > _MAX_GUIDED_CSV_BYTES:
            raise DomainError("source_too_large", {})
        return content
    except (OSError, ValueError):
        raise DomainError(
            "source_unavailable", {"reason": f"{kind}_read_failed"}
        ) from None
    finally:
        if fd is not None:
            os.close(fd)


def preview_csv(
    spec: SourceSpec, as_of: datetime, *, content: bytes | None = None
) -> CsvPreview:
    """Describe one captured file and bind its exact content to the proposal."""
    if spec.kind not in FILE_KINDS or spec.secret_ref is not None:
        raise DomainError(
            "source_unavailable", {"reason": f"{spec.kind}_credentials_unsupported"}
        )
    if content is None:
        content = _read_guided_csv(spec.location, spec.kind)
    digest, version = _csv_identity(spec, content, as_of)
    rows = sanitize_rows(
        parse_file_rows(spec, content, limit=100), mapping=spec.mapping, limit=100
    )
    profile = _profile(spec, rows)
    hints = {}
    unit_columns = [name for name in profile.fields if name.lower() == "unit"]
    if len(unit_columns) == 1 and rows:
        values = {row.get(unit_columns[0]) for row in rows}
        if len(values) == 1:
            unit = next(iter(values))
            if isinstance(unit, str) and unit.strip() and unit != "[redacted]":
                hints["unit"] = unit
    event_column = profile.proposed_mapping.get("event_time")
    if isinstance(event_column, str) and len(rows) >= 3:
        try:
            times = [datetime.fromisoformat(str(row[event_column])) for row in rows]
            intervals = {(b - a).total_seconds() for a, b in itertools.pairwise(times)}
            if intervals == {86400}:
                hints["frequency"] = "1d"
            elif intervals == {3600}:
                hints["frequency"] = "1h"
        except (ValueError, TypeError, KeyError):
            pass
    return CsvPreview(
        profile=profile,
        content_digest=digest,
        proposal_version=version,
        suggestions=hints,
    )


def _csv_identity(spec: SourceSpec, content: bytes, as_of: datetime) -> tuple[str, str]:
    digest = sha256(content).hexdigest()
    proposal = json.dumps(
        {
            "algorithm": "guided-csv-v1",
            "as_of": as_of.astimezone(UTC).isoformat(),
            "spec": spec.model_dump(mode="json"),
            "content_digest": digest,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return digest, sha256(proposal.encode()).hexdigest()


def read_observations(
    spec: SourceSpec,
    *,
    secret_resolver: SecretResolver | None = None,
    max_rows: int | None = None,
) -> tuple[Observation, ...]:
    """Normalize supplied revisions without selecting a vintage or reordering."""
    return _read_with_assumptions(
        spec, secret_resolver=secret_resolver, max_rows=max_rows
    )[0]


def _read_with_assumptions(
    spec: SourceSpec,
    *,
    secret_resolver: SecretResolver | None = None,
    max_rows: int | None = None,
) -> tuple[tuple[Observation, ...], tuple[str, ...]]:
    if max_rows is not None and (type(max_rows) is not int or max_rows < 1):
        raise DomainError("invalid_row_limit", {})
    limit = None if max_rows is None else max_rows + 1
    rows = read_rows(spec, limit, secret_resolver, read_limit=limit)
    if max_rows is not None and len(rows) > max_rows:
        raise DomainError("source_row_limit", {"max_rows": max_rows})
    return _observations_from_rows(spec, rows), source_assumptions(spec, rows)


def _observations_from_rows(spec: SourceSpec, rows) -> tuple[Observation, ...]:
    profile = _profile(spec, rows)
    if profile.unresolved:
        raise DomainError(
            "unresolved_source_mapping", {"unresolved": profile.unresolved}
        )
    zone = ZoneInfo(_constant(spec.mapping, "timezone"))
    calendar_day = is_daily(spec)
    missing_values = _constant(spec.mapping, "missing_values")
    observations = []
    for number, row in enumerate(rows, start=1):
        # Name the failing role so the caller can fix the mapping; the cell value
        # itself is never echoed.
        field, reason = None, "invalid_value"
        try:
            values = {}
            delays = {}
            for role in _ROLES:
                field = role
                mapping, delays[role] = without_delay(role, spec.mapping[role])
                if isinstance(mapping, str):
                    reason = "missing_column"
                    values[role] = row[mapping]
                    # Parquet exports often store identifiers such as revision 1 as integers.
                    if (
                        spec.kind == "parquet"
                        and role in {"series_id", "revision", "unit"}
                        and type(values[role]) is int
                    ):
                        values[role] = str(values[role])
                else:
                    values[role] = mapping["constant"]
                reason = "invalid_value"
                if values[role] == "[redacted]":
                    raise ValueError
            field = "value"
            missing = any(
                _is_missing(spec.kind, values["value"], sentinel)
                for sentinel in missing_values
            )
            if missing:
                values["value"] = None
            elif values["value"] is None or isinstance(values["value"], bool):
                raise ValueError
            for role in ("event_time", "available_at"):
                field, reason = role, "invalid_timestamp"
                values[role] = (
                    parse_timestamp(values[role], zone, calendar_day=calendar_day)
                    + delays[role]
                )
            field, reason = None, "invalid_value"
            observations.append(Observation.model_validate(values))
        except ValidationError as error:
            location = error.errors()[0]["loc"] if error.errors() else ()
            details = {"row": number, "reason": "invalid_type"}
            if location and isinstance(location[0], str):
                details["field"] = location[0]
            raise DomainError("invalid_source_row", details) from None
        except (KeyError, ValueError, TypeError):
            details = {"row": number, "reason": reason}
            if field is not None:
                details["field"] = field
            raise DomainError("invalid_source_row", details) from None
    return tuple(observations)


def capture_confirmed_csv(spec: SourceSpec, proposal_version: str, as_of: datetime):
    content = _read_guided_csv(spec.location, spec.kind)
    if _csv_identity(spec, content, as_of)[1] != proposal_version:
        raise DomainError("source_content_changed", {})
    preview = preview_csv(spec, as_of, content=content)
    raw_rows = parse_file_rows(spec, content, limit=_MAX_GUIDED_CSV_ROWS + 1)
    if len(raw_rows) > _MAX_GUIDED_CSV_ROWS:
        raise DomainError("source_row_limit", {"max_rows": _MAX_GUIDED_CSV_ROWS})
    rows = sanitize_rows(raw_rows, mapping=spec.mapping, limit=None)
    observations = _observations_from_rows(spec, rows)
    snapshot = freeze(
        observations,
        as_of,
        (
            f"source_revision={source_revision(spec)}",
            f"{spec.kind}_content_sha256={preview.content_digest}",
            "Explicit source mapping and time semantics.",
            *calendar_day_assumptions(spec, rows),
        ),
    )
    return preview.profile, snapshot


def ingest_source(
    spec: SourceSpec, as_of: datetime, *, secret_resolver: SecretResolver | None = None
) -> Snapshot:
    """Require explicit semantics, normalize observations, then core freeze."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise DomainError("naive_timestamp", {"field": "as_of"})
    observations, assumptions = _read_with_assumptions(
        spec, secret_resolver=secret_resolver
    )
    return freeze(
        observations,
        as_of,
        (
            f"source_revision={source_revision(spec)}",
            "Explicit source mapping and time semantics.",
            *assumptions,
        ),
    )
