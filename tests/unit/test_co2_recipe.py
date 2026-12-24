"""The Mauna Loa CO2 recipe runs offline, on synthetic data in the raw layout."""

import hashlib
import itertools
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from runpy import run_path

import pytest

DIRECTORY = Path(__file__).resolve().parents[2] / "examples/mauna-loa-co2"
RECIPE = run_path(str(DIRECTORY / "recipe.py"))
MANIFEST = json.loads((DIRECTORY / "manifest.json").read_text(encoding="utf-8"))
FIXTURE = DIRECTORY / MANIFEST["fixture"]["path"]


def test_fixture_is_labelled_synthetic_and_matches_its_checksum():
    content = FIXTURE.read_bytes()
    assert content.startswith(b"# SYNTHETIC")
    assert hashlib.sha256(content).hexdigest() == MANIFEST["fixture"]["sha256"]


def test_absent_days_stay_missing_and_later_days_stay_out(tmp_path):
    path = tmp_path / "observations.csv"
    RECIPE["write_normalized"](RECIPE["parse_raw"](FIXTURE.read_text("utf-8")), path)
    spec = RECIPE["source_spec"](path, MANIFEST)
    snapshot = RECIPE["snapshot_at"](spec, MANIFEST, datetime(2024, 2, 20, tzinfo=UTC))
    values = {row.event_time.date(): row.value for row in snapshot.observations}
    assert values[date(2024, 2, 9)] is not None
    assert values[date(2024, 2, 10)] is None
    assert max(values) == date(2024, 2, 18)
    assert {row.unit for row in snapshot.observations} == {"ppm"}
    assert set(MANIFEST["assumptions"]) <= set(snapshot.assumptions)


def test_partitions_are_ordered_and_share_no_target_day():
    names = ("exploration", "selection", "verification")
    groups = [RECIPE["origins"](MANIFEST, name) for name in names]
    assert [len(group) for group in groups] == [12, 6, 6]
    pairs = itertools.pairwise(itertools.chain(*groups))
    assert all(later - earlier > timedelta(days=14) for earlier, later in pairs)


def test_scores_are_reproducible_and_cover_only_days_after_the_origin(tmp_path):
    first = RECIPE["score"](FIXTURE, tmp_path / "a.db", "selection")
    assert RECIPE["score"](FIXTURE, tmp_path / "a.db", "selection") == first
    assert first["raw_sha256"] == MANIFEST["fixture"]["sha256"]
    assert first["scored_origins"] == MANIFEST["origins"]["selection"]
    assert first["excluded_origins"] == []
    # Fourteen days follow the last usable one; the first is before the origin.
    assert first["scored_days"] == 6 * 13
    assert all(value > 0 for value in first["mae_ppm"].values())


@pytest.mark.parametrize(
    "text",
    [
        "",
        "# only comments\n",
        "year,month,day,decimal,average\n",
        "2024,1,1,2024.0014\n",
        "2024,2,30,2024.1626,420.1\n",
        "2024,1,1,2024.0014,-999.99\n",
        "2024,1,1,2024.0014,nan\n",
        "2024,1,1,2024.0014,420.1\n2024,1,1,2024.0014,420.2\n",
    ],
)
def test_unexpected_files_are_refused(text):
    with pytest.raises(ValueError):
        RECIPE["parse_raw"](text)
