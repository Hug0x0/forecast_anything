"""Raw rows of a registered source by kind, and the assumptions each kind adds."""

from __future__ import annotations

from pathlib import Path

from ..connectors.csv import load_csv_rows, parse_csv_rows
from ..connectors.excel import load_excel_rows, parse_excel_rows
from ..connectors.google_sheets import load_google_sheets
from ..connectors.http_json import SecretResolver, load_http_json, sanitize_rows
from ..connectors.parquet import load_parquet_rows
from ..connectors.public import load_public_series, public_assumptions
from ..contracts import DomainError, Observation, SourceSpec
from .calendar_days import calendar_day_assumptions, without_delay

# Kinds that are a file on this machine, which the guided preview can capture.
FILE_KINDS = frozenset({"csv", "excel", "parquet"})


def _mapped_columns(spec: SourceSpec) -> frozenset[str]:
    return frozenset(
        column
        for role in Observation.model_fields
        for column, _ in [without_delay(role, spec.mapping.get(role))]
        if isinstance(column, str)
    )


def parse_file_rows(spec: SourceSpec, content: bytes, *, limit: int | None):
    """Rows of a captured file, by the rules of its kind."""
    if spec.kind == "parquet":
        return load_parquet_rows(content, mapped=_mapped_columns(spec), limit=None)
    if spec.kind == "excel":
        return parse_excel_rows(content, spec.mapping, limit=limit)
    if content.startswith(b"PK\x03\x04"):
        # A workbook sent as CSV: say what to change instead of "read failed".
        raise DomainError(
            "source_unavailable", {"reason": "excel_file_needs_kind_excel"}
        )
    return parse_csv_rows(content, spec.mapping, limit=limit)


def read_rows(
    spec: SourceSpec,
    limit: int | None,
    resolver: SecretResolver | None,
    *,
    read_limit: int | None = None,
):
    if spec.kind == "http_json":
        return load_http_json(spec, limit=limit, secret_resolver=resolver)
    if spec.kind == "google_sheets":
        return load_google_sheets(spec, limit=limit)
    if spec.kind == "public":
        return load_public_series(spec, limit=limit)
    if spec.secret_ref is not None:
        raise DomainError(
            "source_unavailable", {"reason": f"{spec.kind}_credentials_unsupported"}
        )
    path = Path(spec.location)
    if spec.kind == "parquet":
        rows = load_parquet_rows(path, mapped=_mapped_columns(spec), limit=read_limit)
    elif spec.kind == "excel":
        rows = load_excel_rows(path, spec.mapping, limit=read_limit)
    else:
        rows = load_csv_rows(path, spec.mapping, limit=read_limit)
    return sanitize_rows(
        rows,
        mapping=spec.mapping,
        limit=limit,
    )


def source_assumptions(spec: SourceSpec, rows) -> tuple[str, ...]:
    assumptions = (*calendar_day_assumptions(spec, rows), *public_assumptions(spec))
    if spec.kind == "google_sheets":
        return (
            *assumptions,
            "Current Google Sheets export; history requires retained revision rows.",
        )
    return assumptions
