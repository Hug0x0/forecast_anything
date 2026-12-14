"""Demo receipt renderings and the Downloads helpers: pure functions, no network."""

import json
import os
import re

import pytest
from demo_fixtures import QuantileNaive, synthetic_rows

from forecast_anything import demo
from forecast_anything.contracts import PartitionIntervalCoverage
from forecast_anything.demo_receipt import (
    REPO_URL,
    STATIC_SCHEMA,
    baseline_label,
    count,
    receipt_document,
    static_payload,
    terminal_receipt,
    upcoming,
    verdict,
)
from forecast_anything.downloads import create_exclusive, write_exclusive


@pytest.fixture(scope="module")
def run():
    """One offline backtest shared by the rendering tests."""
    target = demo.demo_target("npm", "vite")
    return demo._backtest(target, QuantileNaive(7), synthetic_rows())


def test_baseline_labels_name_the_comparator_for_daily_data():
    assert baseline_label(1) == "previous-period baseline"
    assert baseline_label(7) == "weekly seasonal baseline"
    assert baseline_label(3) == "seasonal baseline with period 3"


@pytest.mark.parametrize(
    ("comparison", "wording"),
    [
        ("model_lower_mae", "Lower error than the weekly seasonal baseline"),
        ("model_higher_mae", "Higher error than the weekly seasonal baseline"),
        ("equal_mae", "Same error as the weekly seasonal baseline"),
        ("unavailable", "No comparison is available"),
    ],
)
def test_the_verdict_follows_the_final_partition_comparison(run, comparison, wording):
    presentation = run.presentation
    summary = presentation.summary.model_copy(update={"final_comparison": comparison})
    assert verdict(summary) == wording


def test_an_insufficient_backtest_is_not_called_a_verdict(run):
    presentation = run.presentation
    summary = presentation.summary.model_copy(
        update={"status": "insufficient_evidence"}
    )
    assert verdict(summary) == "Not enough evidence to compare yet"


def test_the_terminal_receipt_is_plain_ascii_without_colour(run):
    presentation = run.presentation
    text = terminal_receipt(
        "Forecast Anything demo: npm downloads of vite",
        presentation,
        data_line="730 daily values",
        receipt_path="/tmp/x.html",
        color=False,
    )
    assert text.isascii()
    assert "\x1b" not in text
    assert presentation.summary.interpretation_limit in text
    assert f"Made with Forecast Anything: {REPO_URL}" in text
    assert text.rstrip().endswith("Receipt file: /tmp/x.html")


def test_colour_is_added_only_when_the_caller_asks_for_it(run):
    presentation = run.presentation
    text = terminal_receipt(
        "t", presentation, data_line="d", receipt_path=None, color=True
    )
    assert "\x1b[1m" in text and "Receipt file" not in text


def test_a_band_that_cannot_be_evaluated_says_why(run):
    presentation = run.presentation
    missing = PartitionIntervalCoverage(
        partition="final",
        covered_cells=0,
        interval_cells=0,
        interval_coverage_reason="no_interval_quantiles",
    )
    coverage = [
        item if item.partition != "final" else missing
        for item in presentation.summary.partition_interval_coverage
    ]
    summary = presentation.summary.model_copy(
        update={"partition_interval_coverage": tuple(coverage)}
    )
    text = terminal_receipt(
        "t",
        presentation.model_copy(update={"summary": summary}),
        data_line="d",
        receipt_path=None,
    )
    assert re.search(r"^final\s.*n/a \(no 10-90% band\)$", text, re.M)


def test_the_embedded_payload_cannot_close_its_own_script_element(run):
    presentation, final = run.presentation, run.final
    payload = static_payload(presentation, final)
    payload["presentation"]["summary"]["assumptions"] = ["</script><b>break out</b>"]
    html = receipt_document("<html><body><div id=root></div></body></html>", payload)

    assert "</script><b>" not in html
    [embedded] = re.findall(
        r'<script type="application/json" id="fa-static-receipt">(.*?)</script>',
        html,
        re.S,
    )
    recovered = json.loads(embedded)
    assert recovered["schema_version"] == STATIC_SCHEMA
    assert recovered["presentation"]["summary"]["assumptions"] == [
        "</script><b>break out</b>"
    ]
    assert html.index("fa-static-receipt") < html.index("</body>")


def test_a_view_without_a_body_is_refused():
    with pytest.raises(ValueError, match="no body"):
        receipt_document("<html></html>", {})


def test_the_built_view_embeds_the_receipt_as_one_file(run):
    presentation, final = run.presentation, run.final
    built = demo.VIEW_PATH.read_text(encoding="utf-8")
    html = receipt_document(built, static_payload(presentation, final))
    assert html.startswith(built[: built.rindex("</body>")])
    assert html.endswith(built[built.rindex("</body>") :])


def test_the_next_forecast_uses_the_backtest_model_horizon_and_leads(run):
    forecast = run.forecast
    assert run.forecast_failure is None and forecast is not None
    leads = run.presentation.summary.scored_lead_steps
    model = [point for point in forecast.points if point.node_id == "model"]
    # Skipped leads plus the horizon, as every backtest origin forecast them.
    assert len(model) == max(leads) - 1 + run.presentation.summary.selection.horizon
    started = [point for point in model if point.started_before_issue]
    assert len(upcoming(forecast)) == len(model) - len(started) > 0
    assert all(point.timestamp > forecast.as_of for point in upcoming(forecast))
    assert forecast.baseline_node_id == "baseline"


def test_the_terminal_receipt_leads_with_the_next_days(run):
    text = terminal_receipt(
        "t",
        run.presentation,
        forecast=run.forecast,
        data_line="d",
        receipt_path=None,
    )
    days = len(upcoming(run.forecast))
    assert f"Next {days} days, downloads, issued" in text
    assert text.index("Next ") < text.index("Backtest on past days")
    first = upcoming(run.forecast)[0]
    assert first.timestamp.strftime("%a %Y-%m-%d") in text
    assert text.isascii()


def test_a_missing_next_forecast_keeps_the_backtest_receipt(run):
    text = terminal_receipt(
        "t", run.presentation, forecast=None, data_line="d", receipt_path=None
    )
    assert "Next days  not available; the backtest below still applies." in text
    assert "Relative MAE" in text


def test_the_static_payload_carries_the_next_forecast_only_when_issued(run):
    with_forecast = static_payload(
        run.presentation, run.final, run.forecast, run.recent
    )
    assert with_forecast["forecast"]["schema_version"] == "forecast-presentation-v1"
    recent = with_forecast["recent_actuals"]
    assert len(recent) == demo.RECENT_DAYS
    # The chart's context ends where the forecast's history ends.
    first = min(point.timestamp for point in run.forecast.points)
    assert recent[-1]["timestamp"] < first.isoformat()
    assert "forecast" not in static_payload(run.presentation, run.final)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (None, "-"),
        (0, "0"),
        (12.34, "12.3"),
        (957_400, "957K"),
        (1_123_456, "1.12M"),
        (-2_500, "-2.5K"),
        (3.2e9, "3.2B"),
    ],
)
def test_counts_use_three_significant_figures_like_the_view(value, text):
    assert count(value) == text


def test_a_new_file_gets_the_first_free_name_and_never_overwrites(tmp_path):
    assert write_exclusive(tmp_path, "receipt", ".html", b"one") == "receipt.html"
    assert write_exclusive(tmp_path, "receipt", ".html", b"two") == "receipt-2.html"
    assert (tmp_path / "receipt.html").read_bytes() == b"one"
    assert (tmp_path / "receipt-2.html").read_bytes() == b"two"


@pytest.mark.skipif(os.name != "posix", reason="symbolic links are POSIX-only here")
def test_a_link_at_the_target_name_is_never_followed(tmp_path):
    victim = tmp_path / "elsewhere.txt"
    victim.write_text("keep me")
    (tmp_path / "receipt.html").symlink_to(victim)

    name = write_exclusive(tmp_path, "receipt", ".html", b"new")

    assert name == "receipt-2.html"
    assert victim.read_text() == "keep me"


def test_create_exclusive_reports_when_every_name_is_taken(tmp_path, monkeypatch):
    monkeypatch.setattr("forecast_anything.downloads.MAX_NAME_ATTEMPTS", 2)
    (tmp_path / "a.png").write_bytes(b"x")
    (tmp_path / "a-2.png").write_bytes(b"x")
    with pytest.raises(FileExistsError):
        create_exclusive(tmp_path, "a", ".png")


def test_the_downloads_folder_falls_back_to_home_with_a_label_only(tmp_path):
    from forecast_anything.downloads import downloads_folder

    assert downloads_folder(tmp_path) == (tmp_path.resolve(), "home folder")
    (tmp_path / "Downloads").mkdir()
    assert downloads_folder(tmp_path) == (
        (tmp_path / "Downloads").resolve(),
        "Downloads",
    )


def test_the_receipt_names_the_model_that_ran(run):
    from forecast_anything.demo_receipt import terminal_receipt

    text = terminal_receipt(
        "Forecast Anything demo: npm vite",
        run.presentation,
        data_line="npm downloads",
        receipt_path=None,
        model_label="Chronos-3 Small",
    )
    assert "Model     Chronos-3 Small, pinned checkpoint, CPU" in text
    assert "Timestral" not in text
