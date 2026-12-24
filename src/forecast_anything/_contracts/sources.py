"""Source configuration, profiling, observations, and snapshots."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    Field,
    FiniteFloat,
    JsonValue,
    StringConstraints,
    model_validator,
)

from .common import Contract, Identifier

SourceKind = Literal["csv", "excel", "parquet", "http_json", "public", "google_sheets"]
PublicSourceProvider = Literal[
    "npm_downloads",
    "pypi_downloads",
    "wikipedia_pageviews",
    "unique_devices",
    "packagist_downloads",
]


class Observation(Contract):
    series_id: Identifier
    event_time: AwareDatetime
    available_at: AwareDatetime
    revision: Identifier
    value: FiniteFloat | None
    unit: Identifier


class Snapshot(Contract):
    snapshot_id: Identifier
    as_of: AwareDatetime
    observations: tuple[Observation, ...]
    assumptions: tuple[str, ...]


class SnapshotSummary(Contract):
    snapshot_id: Identifier
    as_of: AwareDatetime
    observation_count: Annotated[int, Field(ge=0, strict=True)]
    series_count: Annotated[int, Field(ge=0, strict=True)]
    missing_count: Annotated[int, Field(ge=0, strict=True)]
    revision_count: Annotated[int, Field(ge=0, strict=True)]
    event_time_start: AwareDatetime | None
    event_time_end: AwareDatetime | None
    available_at_start: AwareDatetime | None
    available_at_end: AwareDatetime | None
    assumption_count: Annotated[int, Field(ge=0, strict=True)]
    assumptions: Annotated[tuple[str, ...], Field(max_length=16)]
    assumptions_truncated: bool


class SnapshotSeriesSummary(Contract):
    snapshot_id: Identifier
    series_id: Identifier
    observation_count: Annotated[int, Field(ge=0, strict=True)]
    missing_count: Annotated[int, Field(ge=0, strict=True)]
    revision_count: Annotated[int, Field(ge=0, strict=True)]
    unit_count: Annotated[int, Field(ge=0, strict=True)]
    units: Annotated[tuple[str, ...], Field(max_length=8)]
    units_truncated: bool
    event_time_start: AwareDatetime | None
    event_time_end: AwareDatetime | None
    available_at_start: AwareDatetime | None
    available_at_end: AwareDatetime | None


class SnapshotSeriesPage(Contract):
    snapshot_id: Identifier
    series: tuple[SnapshotSeriesSummary, ...]
    next_offset: Annotated[int, Field(ge=0, strict=True)] | None


class SourceSpec(Contract):
    """Registered source configuration. Mapping is explicit; see profiling module.

    secret_ref names a source-scoped injected credential, never a literal token.
    Locations and secret references must not be passed to agents or logs.
    """

    source_id: Identifier
    kind: SourceKind
    location: Annotated[str, StringConstraints(min_length=1)] = Field(repr=False)
    secret_ref: Identifier | None = Field(default=None, repr=False)
    mapping: dict[str, JsonValue] = Field(default_factory=dict)
    refresh_seconds: Annotated[int, Field(gt=0, strict=True)]


class SourceField(Contract):
    data_type: Literal[
        "string", "integer", "number", "boolean", "datetime", "null", "mixed"
    ]
    nullable: bool


SourceSampleValue = str | bool | int | FiniteFloat | None


class SourceProfile(Contract):
    """Sanitized agent-facing view, bounded independently of source size."""

    source_id: Identifier
    source_revision: Identifier | None = None
    fields: dict[str, SourceField]
    proposed_mapping: dict[str, JsonValue]
    unresolved: tuple[str, ...]
    assumptions: tuple[str, ...]
    sample_rows: Annotated[
        tuple[dict[str, SourceSampleValue], ...], Field(max_length=100)
    ] = ()


class PublicSourceRequest(Contract):
    """A named public daily series; the core fixes its URL, mapping and timing.

    target is an npm package (``react``, ``@scope/name``), a PyPI project, a Wikipedia
    article (``en:Christmas``) for ``wikipedia_pageviews``, a Wikipedia language
    code (``it``) for ``unique_devices``, or a Packagist package
    (``laravel/framework``) for ``packagist_downloads``. start bounds the
    history. When omitted, the core uses its documented default window.
    """

    source_id: Identifier
    provider: PublicSourceProvider
    target: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    start: date | None = None
    refresh_seconds: Annotated[int, Field(gt=0, strict=True)] = 86400


class CsvPreviewRequest(Contract):
    spec: SourceSpec
    as_of: AwareDatetime


class CsvConfirmation(Contract):
    adapter_session: (
        Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | None
    ) = None
    key: Identifier
    spec: SourceSpec
    proposal_version: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    as_of: AwareDatetime


class CsvPreview(Contract):
    suggestions: dict[str, str] = Field(default_factory=dict)
    profile: SourceProfile
    content_digest: str
    proposal_version: str


class SourceView(Contract):
    source_id: Identifier
    revision: Identifier
    kind: SourceKind
    refresh_seconds: int


class SourceConfiguration(Contract):
    source_id: Identifier
    kind: SourceKind
    location: str = Field(repr=False)
    mapping: dict[str, JsonValue]
    refresh_seconds: int
    has_secret_ref: bool


class SourceRegistration(SourceView):
    profile: SourceProfile
    job_id: Identifier
    epoch_id: Identifier


class CapturedValue(Contract):
    series_id: Identifier
    event_time: AwareDatetime
    value: FiniteFloat | None
    unit: Identifier


class CaptureSummary(Contract):
    """What one confirmed capture kept, and what it left out.

    Every row read is either stored, not yet available at the cutoff, or collapsed
    into a stored observation (identical duplicate or superseded revision).
    """

    rows_read: Annotated[int, Field(ge=0, strict=True)]
    stored: Annotated[int, Field(ge=0, strict=True)]
    not_yet_available: Annotated[int, Field(ge=0, strict=True)]
    collapsed: Annotated[int, Field(ge=0, strict=True)]
    missing_values: Annotated[int, Field(ge=0, strict=True)]
    series_count: Annotated[int, Field(ge=0, strict=True)]
    first: CapturedValue | None
    last: CapturedValue | None

    @model_validator(mode="after")
    def _rows_add_up(self) -> CaptureSummary:
        if self.rows_read != self.stored + self.not_yet_available + self.collapsed:
            raise ValueError("capture rows do not add up")
        return self


class CsvConfirmationResult(SourceRegistration):
    replayed: bool
    session_grant: bool = False
    capture: CaptureSummary | None = None


class SourceRefreshRequest(Contract):
    key: Identifier
