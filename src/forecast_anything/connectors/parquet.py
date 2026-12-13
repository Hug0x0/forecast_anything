"""Bounded, single-file Parquet input for explicitly mapped sources."""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..contracts import DomainError

_MAX_BYTES = 64 * 1024 * 1024
_MAX_ROWS = 100_000


def _scalar(value: Any) -> Any:
    if isinstance(value, date):
        # Preserve naive wall times for the source's explicit timezone mapping.
        return value.isoformat()
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise DomainError("invalid_source_data", {"reason": "nonfinite_number"})
    return value


def _column_type(dtype: Any) -> Any:
    import pyarrow as pa

    if pa.types.is_dictionary(dtype):
        dtype = dtype.value_type
    if pa.types.is_timestamp(dtype):
        # A safe cast rejects sub-microsecond loss and preserves aware instants.
        return pa.timestamp("us", tz="UTC" if dtype.tz else None)
    if not (
        pa.types.is_date(dtype)
        or pa.types.is_string(dtype)
        or pa.types.is_large_string(dtype)
        or pa.types.is_integer(dtype)
        or pa.types.is_floating(dtype)
        or pa.types.is_decimal(dtype)
        or pa.types.is_boolean(dtype)
        or pa.types.is_null(dtype)
    ):
        raise DomainError("invalid_source_data", {"reason": "unsupported_parquet_type"})
    return dtype


def load_parquet_rows(
    path: Path, *, limit: int | None = None
) -> tuple[dict[str, Any], ...]:
    """Read one local file, with separate bounds on encoded and decoded data."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        raise DomainError(
            "source_unavailable",
            {
                "reason": "parquet_extra_required",
                "install": "forecast-anything[parquet]",
            },
        ) from None

    try:
        if not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            content = stream.read(_MAX_BYTES + 1)
        if len(content) > _MAX_BYTES:
            raise DomainError("source_too_large", {})
        # A byte buffer avoids dataset discovery, partition inference and URI handling.
        with pq.ParquetFile(
            pa.BufferReader(content), arrow_extensions_enabled=False
        ) as file:
            meta = file.metadata
            if meta.num_rows > _MAX_ROWS:
                raise DomainError("source_row_limit", {"max_rows": _MAX_ROWS})
            if (
                sum(
                    meta.row_group(i).total_byte_size
                    for i in range(meta.num_row_groups)
                )
                > _MAX_BYTES
            ):
                raise DomainError("source_too_large", {})
            fields = file.schema_arrow
            if (
                not fields.names
                or not all(fields.names)
                or len(set(fields.names)) != len(fields)
            ):
                raise DomainError(
                    "invalid_source_data", {"reason": "invalid_parquet_header"}
                )
            schema = pa.schema([(f.name, _column_type(f.type)) for f in fields])
            rows: list[dict[str, Any]] = []
            decoded = 0
            for batch in file.iter_batches(
                batch_size=min(limit or 1024, 1024), use_threads=False
            ):
                if limit is not None:
                    batch = batch.slice(0, limit - len(rows))
                batch = batch.cast(schema)
                decoded += batch.nbytes
                if decoded > _MAX_BYTES:
                    raise DomainError("source_too_large", {})
                rows.extend(
                    {key: _scalar(value) for key, value in row.items()}
                    for row in batch.to_pylist()
                )
                if limit is not None and len(rows) >= limit:
                    break
            return tuple(rows)
    except (OSError, ValueError, TypeError, OverflowError, pa.ArrowException):
        raise DomainError(
            "source_unavailable", {"reason": "parquet_read_failed"}
        ) from None
