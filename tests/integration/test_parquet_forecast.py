"""An explicitly mapped local Parquet source reaches the offline runtime."""

from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from runtime_fixtures import T, graph

from forecast_anything.contracts import SourceSpec
from forecast_anything.providers.baseline import SeasonalNaiveProvider
from forecast_anything.runtime import Runtime
from forecast_anything.sources.catalog import ingest_source, inspect_source
from forecast_anything.store import Ledger


def test_parquet_forecast_freezes_only_available_revisions(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    zone = ZoneInfo("Europe/Rome")
    events = [
        (T - timedelta(hours=i)).astimezone(zone).replace(tzinfo=None)
        for i in (4, 3, 2, 1, 1)
    ]
    published = T.astimezone(ZoneInfo("America/New_York"))
    table = pa.table(
        {
            "observed": events,
            "published": [published] * 4 + [published + timedelta(hours=1)],
            "edition": [1, 1, 1, 1, 2],
            "amount": [10, 20, 10, 20, 999],
        }
    )
    path = tmp_path / "history.parquet"
    pq.write_table(table, path, row_group_size=2)
    spec = SourceSpec(
        source_id="data",
        kind="parquet",
        location=str(path),
        refresh_seconds=3600,
        mapping={
            "series_id": {"constant": "s"},
            "event_time": "observed",
            "available_at": "published",
            "revision": "edition",
            "value": "amount",
            "unit": {"constant": "count"},
            "frequency": {"constant": "1h"},
            "timezone": {"constant": zone.key},
            "calendar": {"constant": "gregorian"},
            "missing_values": {"constant": []},
        },
    )
    profile = inspect_source(spec)
    assert profile.unresolved == ()
    assert profile.fields["observed"].data_type == "datetime"
    assert profile.fields["published"].data_type == "datetime"
    frozen = ingest_source(spec, T)
    assert len(frozen.observations) == 4
    assert frozen.observations[0].event_time == T - timedelta(hours=4)
    assert frozen.observations[0].available_at == T
    assert frozen.observations[-1].revision == "1"
    assert ingest_source(spec, T + timedelta(hours=1)).observations[-1].value == 999
    runtime = Runtime(
        Ledger(tmp_path / "ledger.sqlite"),
        {"seasonal_naive": SeasonalNaiveProvider(1)},
        {},
        lambda: T,
    )
    run = runtime.run(graph(), {"data": frozen}, T, "forecast-key")
    assert run.state == "completed"
    assert run.results["prediction"].point == ((10, 20, 10),)
