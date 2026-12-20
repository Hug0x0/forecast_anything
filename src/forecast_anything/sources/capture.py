"""Confirmed guided capture: freeze one approved file and report what it kept."""

from datetime import datetime

from ..connectors.http_json import sanitize_rows
from ..contracts import (
    CapturedValue,
    CaptureSummary,
    DomainError,
    Observation,
    Snapshot,
    SourceProfile,
    SourceSpec,
)
from ..temporal import freeze
from .calendar_days import calendar_day_assumptions
from .catalog import source_revision
from .profiling import (
    _MAX_GUIDED_CSV_ROWS,
    _csv_identity,
    _observations_from_rows,
    _read_guided_csv,
    preview_csv,
)
from .reading import parse_file_rows


def capture_confirmed_csv(
    spec: SourceSpec, proposal_version: str, as_of: datetime
) -> tuple[SourceProfile, Snapshot, CaptureSummary]:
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
    return preview.profile, snapshot, summarize_capture(observations, snapshot, as_of)


def summarize_capture(
    observations: tuple[Observation, ...], snapshot: Snapshot, as_of: datetime
) -> CaptureSummary:
    """Count each row once by its fate, using the same rule freeze applies.

    Rows not yet available at the cutoff are excluded before selection. Of the
    rest, the stored observations are the snapshot's; everything else collapsed.
    """
    not_yet_available = sum(1 for o in observations if o.available_at > as_of)
    stored = snapshot.observations
    ordered = sorted(stored, key=lambda o: (o.event_time, o.series_id))
    return CaptureSummary(
        rows_read=len(observations),
        stored=len(stored),
        not_yet_available=not_yet_available,
        collapsed=len(observations) - not_yet_available - len(stored),
        missing_values=sum(1 for o in stored if o.value is None),
        series_count=len({o.series_id for o in stored}),
        first=_captured(ordered[0]) if ordered else None,
        last=_captured(ordered[-1]) if ordered else None,
    )


def _captured(observation: Observation) -> CapturedValue:
    return CapturedValue(
        series_id=observation.series_id,
        event_time=observation.event_time,
        value=observation.value,
        unit=observation.unit,
    )
