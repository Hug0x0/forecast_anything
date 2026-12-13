"""Raw rows of a registered source by kind, and the assumptions each kind adds."""

from __future__ import annotations

from pathlib import Path

from ..connectors.csv import load_csv_rows
from ..connectors.http_json import SecretResolver, load_http_json, sanitize_rows
from ..connectors.parquet import load_parquet_rows
from ..connectors.public import load_public_series, public_assumptions
from ..contracts import DomainError, SourceSpec
from .calendar_days import calendar_day_assumptions


def read_rows(
    spec: SourceSpec,
    limit: int | None,
    resolver: SecretResolver | None,
    *,
    read_limit: int | None = None,
):
    if spec.kind == "http_json":
        return load_http_json(spec, limit=limit, secret_resolver=resolver)
    if spec.kind == "public":
        return load_public_series(spec, limit=limit)
    if spec.secret_ref is not None:
        raise DomainError(
            "source_unavailable", {"reason": f"{spec.kind}_credentials_unsupported"}
        )
    reader = load_parquet_rows if spec.kind == "parquet" else load_csv_rows
    return sanitize_rows(
        reader(Path(spec.location), limit=read_limit),
        mapping=spec.mapping,
        limit=limit,
    )


def source_assumptions(spec: SourceSpec, rows) -> tuple[str, ...]:
    return (*calendar_day_assumptions(spec, rows), *public_assumptions(spec))
