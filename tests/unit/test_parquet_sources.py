"""Local Parquet source boundaries and interpretation."""

import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from source_fixtures import AS_OF, MAPPING

from forecast_anything.connectors import parquet
from forecast_anything.contracts import DomainError, SourceSpec
from forecast_anything.sources.profiling import (
    ingest_source,
    inspect_source,
    read_observations,
)


@pytest.fixture
def spec(tmp_path):
    return SourceSpec(
        source_id="sales",
        kind="parquet",
        location=str(tmp_path / "private.parquet"),
        refresh_seconds=60,
        mapping=MAPPING,
    )


def write(spec, **columns):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    pq.write_table(pa.table(columns), spec.location)


def test_extra_is_optional(spec, monkeypatch):
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    with pytest.raises(DomainError, match="source_unavailable") as error:
        inspect_source(spec)
    assert error.value.details["install"] == "forecast-anything[parquet]"


def test_parquet_refuses_credentials_before_reading(spec):
    spec.secret_ref = "private-reference"
    with pytest.raises(DomainError, match="source_unavailable") as error:
        inspect_source(spec)
    assert error.value.details == {"reason": "parquet_credentials_unsupported"}


def test_unavailable_and_invalid_files_omit_paths_and_content(spec):
    pytest.importorskip("pyarrow.parquet")
    for data in (None, b"private-content"):
        if data:
            Path(spec.location).write_bytes(data)
        with pytest.raises(DomainError, match="source_unavailable") as error:
            inspect_source(spec)
        assert error.value.details == {"reason": "parquet_read_failed"}
        assert "private" not in error.value.model_dump_json()


def test_explicit_mapping_dates_decimals_and_nulls(spec):
    write(
        spec,
        date=[date(2026, 10, 21), date(2026, 10, 22)],
        published=[AS_OF, AS_OF],
        edition=["a", "a"],
        amount=[Decimal("2.50"), None],
    )
    spec.mapping.pop("timezone")
    assert "timezone" in inspect_source(spec).unresolved
    with pytest.raises(DomainError, match="unresolved_source_mapping"):
        ingest_source(spec, AS_OF)
    spec.mapping["timezone"] = {"constant": "Europe/Rome"}
    with pytest.raises(DomainError, match="invalid_source_row"):
        ingest_source(spec, AS_OF)
    spec.mapping["missing_values"] = {"constant": [None]}
    frozen = ingest_source(spec, AS_OF)
    assert frozen.observations[0].event_time == datetime(2026, 10, 21, tzinfo=UTC)
    assert [row.value for row in frozen.observations] == [2.5, None]


@pytest.mark.parametrize("month,day", [(3, 29), (10, 25)])
def test_dst_gaps_and_folds_do_not_guess_an_offset(spec, month, day):
    spec.mapping["timezone"] = {"constant": "Europe/Rome"}
    write(
        spec,
        date=[datetime(2026, month, day, 2, 30)],
        published=[AS_OF],
        edition=["a"],
        amount=[1],
    )
    with pytest.raises(DomainError, match="invalid_source_row") as error:
        ingest_source(spec, AS_OF)
    assert error.value.details["field"] == "event_time"


@pytest.mark.parametrize("cell", [b"bytes", [1], {"nested": 1}])
def test_rejects_binary_and_nested_columns_even_if_unmapped(spec, cell):
    write(spec, amount=[1], other=[cell])
    with pytest.raises(DomainError, match="invalid_source_data") as error:
        inspect_source(spec)
    assert error.value.details["reason"] == "unsupported_parquet_type"


def test_sample_scans_for_secrets_beyond_the_first_100_rows(spec):
    value = "opaque-private-value"
    write(spec, notes=[value] * 101, api_key=[""] * 100 + [value])
    profile = inspect_source(spec)
    assert len(profile.sample_rows) == 100
    assert profile.sample_rows[0]["notes"] == "[redacted]"
    assert "api_key" not in profile.fields
    assert value not in profile.model_dump_json()
    spec.mapping["series_id"] = {"constant": value}
    with pytest.raises(DomainError, match="invalid_source_mapping"):
        inspect_source(spec)


def test_row_budget_and_caller_limit_never_truncate_ingestion(spec, monkeypatch):
    write(spec, amount=[1, 2, 3])
    with pytest.raises(DomainError, match="source_row_limit") as error:
        read_observations(spec, max_rows=1)
    assert error.value.details["max_rows"] == 1
    monkeypatch.setattr(parquet, "_MAX_ROWS", 2)
    with pytest.raises(DomainError, match="source_row_limit") as error:
        inspect_source(spec)
    assert error.value.details["max_rows"] == 2


def test_bounds_file_and_decoded_bytes_independently(spec, monkeypatch):
    pa = pytest.importorskip("pyarrow")
    write(spec, notes=pa.array(["x" * 100] * 200).dictionary_encode())
    size = Path(spec.location).stat().st_size
    assert size < 20_000
    for limit in (size - 1, size):
        monkeypatch.setattr(parquet, "_MAX_BYTES", limit)
        with pytest.raises(DomainError, match="source_too_large"):
            inspect_source(spec)


def test_compressed_row_groups_cannot_hide_an_oversized_source(spec, monkeypatch):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    table = pa.table({"amount": [42] * 1000})
    pq.write_table(
        table,
        spec.location,
        use_dictionary=False,
        compression="gzip",
        row_group_size=500,
    )
    size = Path(spec.location).stat().st_size
    assert size < table.nbytes
    monkeypatch.setattr(parquet, "_MAX_BYTES", size)
    with pytest.raises(DomainError, match="source_too_large"):
        read_observations(spec, max_rows=1)


def test_duplicate_names_cannot_silently_replace_a_column(spec):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    pq.write_table(pa.table([[1], [2]], names=["amount", "amount"]), spec.location)
    with pytest.raises(DomainError, match="invalid_source_data") as error:
        inspect_source(spec)
    assert error.value.details["reason"] == "invalid_parquet_header"


def test_rejects_submicrosecond_timestamps_instead_of_moving_a_cutoff(spec):
    pa = pytest.importorskip("pyarrow")
    write(spec, published=pa.array([1], type=pa.timestamp("ns", tz="UTC")))
    with pytest.raises(DomainError, match="source_unavailable") as error:
        inspect_source(spec)
    assert error.value.details == {"reason": "parquet_read_failed"}


def test_rejects_nonfinite_numbers(spec):
    write(spec, amount=[float("nan")])
    with pytest.raises(DomainError, match="invalid_source_data") as error:
        inspect_source(spec)
    assert error.value.details["reason"] == "nonfinite_number"
