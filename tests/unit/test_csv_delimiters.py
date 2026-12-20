"""Mapped CSV files use the same explicit delimiter on every read path."""

import csv
from pathlib import Path

import pytest
from source_fixtures import AS_OF, MAPPING, csv_source

from forecast_anything.contracts import DomainError, ForecastRequest
from forecast_anything.providers.baseline import SeasonalNaiveProvider
from forecast_anything.sources.capture import capture_confirmed_csv
from forecast_anything.sources.profiling import (
    ingest_source,
    preview_csv,
)


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_delimited_csv_previews_confirms_and_forecasts(tmp_path, delimiter):
    mapping = {**MAPPING, "delimiter": {"constant": delimiter}}
    source = csv_source(tmp_path, mapping=mapping)
    note = "shop; north,\twest"
    with Path(source.location).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=delimiter)
        writer.writerow(["date", "published", "edition", "amount", "note"])
        for day, amount in [(21, 10), (22, 12.5), (23, 15)]:
            date = f"2026-10-{day}"
            writer.writerow([date, date, "a", amount, note])

    preview = preview_csv(source, AS_OF)
    assert preview.profile.unresolved == ()
    assert preview.profile.sample_rows[0]["note"] == note
    _, snapshot, _ = capture_confirmed_csv(source, preview.proposal_version, AS_OF)
    assert snapshot.observations == ingest_source(source, AS_OF).observations
    result = SeasonalNaiveProvider(period=2).forecast(
        ForecastRequest(snapshot=snapshot, horizon=2, frequency="1d", known_future=None)
    )
    assert result.point == ((12.5, 15),)


@pytest.mark.parametrize(
    "setting",
    [
        ";",
        {"constant": "|"},
        {"constant": ";;"},
        {"constant": []},
        {"constant": ";", "column": "date"},
    ],
)
def test_invalid_delimiter_is_a_mapping_error(tmp_path, setting):
    source = csv_source(tmp_path, mapping={**MAPPING, "delimiter": setting})
    for read in (preview_csv, ingest_source):
        with pytest.raises(DomainError) as error:
            read(source, AS_OF)
        assert error.value.code == "invalid_source_mapping"
        assert error.value.details == {"reason": "invalid_delimiter"}


def test_default_comma_snapshot_is_unchanged(tmp_path, monkeypatch):
    # The source location is part of the revision, so keep it stable.
    monkeypatch.chdir(tmp_path)
    source = csv_source(
        Path("."),
        "date,published,edition,amount\n2026-10-22,2026-10-22,a,1\n2026-10-23,2026-10-23,b,2\n",
        MAPPING,
    )
    assert ingest_source(source, AS_OF).snapshot_id == (
        "6bed63dd5dcfbc4e216e08c052bd8855f9873bc618989efa25187d621fe6ff0f"
    )
