"""The published 25-series test: an unchanged protocol and one set of numbers."""

import json
import re
from hashlib import sha256
from pathlib import Path

BENCHMARKS = Path(__file__).resolve().parents[2] / "benchmarks"
RESULTS = json.loads(
    (BENCHMARKS / "public-series" / "results.json").read_text(encoding="utf-8")
)
PAGE = (BENCHMARKS / "public-series-results.md").read_text(encoding="utf-8")
PERIODS = ("exploration", "selection", "final")


def test_the_original_protocol_is_the_recorded_file():
    original = (BENCHMARKS / "public-series" / "preregistration.it.md").read_bytes()
    digest = sha256(original).hexdigest()

    assert digest == RESULTS["protocol_sha256"]
    for name in ("public-series-results.md", "public-series-protocol.md"):
        assert digest in (BENCHMARKS / name).read_text(encoding="utf-8")


def test_the_pass_mark_gives_the_published_outcome():
    for series in RESULTS["series"]:
        periods = [series["partitions"][name] for name in PERIODS]
        coverage = series["interval_hits"] / series["interval_cells"]
        passes = (
            all(period["relative_mae"] < 1 for period in periods)
            and all(period["evaluated_origins"] >= 6 for period in periods)
            and 0.70 <= coverage <= 0.90
        )
        assert passes == series["passed"], series["series"]
    assert sum(series["passed"] for series in RESULTS["series"]) == RESULTS["passed"]
    assert (RESULTS["passed"], RESULTS["total"], len(RESULTS["series"])) == (12, 25, 25)


def test_the_page_lists_every_series_with_the_recorded_numbers():
    rows = re.findall(r"^\| (?:npm|PyPI|Wikipedia) .*$", PAGE, re.MULTILINE)

    assert len(rows) == len(RESULTS["series"])
    for row, series in zip(rows, RESULTS["series"], strict=True):
        cells = [cell.strip(" *") for cell in row.strip("|").split("|")]
        coverage = series["interval_hits"] / series["interval_cells"]
        assert cells[1:] == [
            "passed" if series["passed"] else "failed",
            *(f"{series['partitions'][p]['relative_mae']:.3f}" for p in PERIODS),
            f"{coverage:.1%}",
        ]


def test_the_corrected_npm_run_keeps_every_outcome():
    first = {series["series"]: series for series in RESULTS["series"]}
    rerun = RESULTS["npm_rerun"]

    assert rerun["counts_towards_result"] is False
    assert len(rerun["series"]) == 9
    for series in rerun["series"]:
        original = first[series["series"]]
        before, after = (
            item["partitions"]["final"]["relative_mae"] for item in (original, series)
        )
        package = series["series"].removeprefix("npm_")
        assert series["passed"] == original["passed"]
        assert after < 1
        assert f"| `{package}` | {before:.3f} | {after:.3f} |" in PAGE


def test_the_opening_numbers_follow_from_the_results():
    ratios = [
        period["relative_mae"]
        for series in RESULTS["series"]
        for period in series["partitions"].values()
    ]
    cells = sum(series["interval_cells"] for series in RESULTS["series"])
    hits = sum(series["interval_hits"] for series in RESULTS["series"])

    assert f"{sum(r < 1 for r in ratios)} of {len(ratios)} comparisons" in PAGE
    assert f"{hits / cells:.1%} of the time**, over {cells:,} scored days" in PAGE
