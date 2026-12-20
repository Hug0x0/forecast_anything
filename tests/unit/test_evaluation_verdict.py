"""The verdict on a recorded evaluation is derived at read time, never stored."""

from types import SimpleNamespace

import pytest
from evaluation_fixtures import actuals, graph, run

from forecast_anything.contracts import EvaluationRecord
from forecast_anything.evaluation.records import evaluate_run
from forecast_anything.presentations import present_evaluation
from forecast_anything.presentations.backtest import headline


def score(mae, *, status="evaluated", baseline=None, reason=None, relative=None):
    value = {"status": status, "count": 2, "mae": mae, "pinball": {}, "intervals": {}}
    if baseline is not None or reason is not None:
        value.update(
            baseline_node_id=baseline,
            relative_mae=relative,
            relative_mae_reason=reason,
        )
    return value


def record(metrics, *, status="evaluated"):
    return EvaluationRecord(
        evaluation_id="evaluation-1",
        run_id="run-1",
        actuals_snapshot_id="actuals-1",
        status=status,
        metrics=metrics,
        origin_count=1,
        assumptions=("evaluation=v2;forecast",),
    )


def compared(model, baseline, *, relative=None, reason=None):
    return {
        "model": score(model, baseline="baseline", relative=relative, reason=reason),
        "baseline": score(baseline),
    }


def test_model_with_lower_error_says_so():
    view = present_evaluation(record(compared(5.0, 25.0, relative=0.2)))
    assert view.baseline_comparison.comparison == "model_lower_mae"
    assert view.verdict_text == (
        "On this forecast the model did better than the seasonal baseline: "
        "average error 5 vs 25."
    )


def test_model_with_higher_error_says_so_with_both_errors():
    view = present_evaluation(record(compared(25.0, 5.0, relative=5.0)))
    assert view.baseline_comparison.comparison == "model_higher_mae"
    assert view.baseline_comparison.relative_mae == 5.0
    assert view.verdict_text == (
        "On this forecast the model did worse than the seasonal baseline: "
        "average error 25 vs 5."
    )


def test_equal_error_is_reported_as_equal():
    view = present_evaluation(record(compared(5.0, 5.0, relative=1.0)))
    assert view.baseline_comparison.comparison == "equal_mae"
    assert "matched the seasonal baseline" in view.verdict_text


def test_a_record_without_a_recorded_baseline_has_no_comparison():
    metrics = {"model": score(5.0), "baseline": score(25.0)}
    view = present_evaluation(record(metrics))
    assert view.baseline_comparison.reason == "no_baseline_recorded"
    assert view.baseline_comparison.comparison == "unavailable"
    assert view.verdict_text == (
        "No seasonal baseline was recorded for this forecast, so there is no comparison."
    )


def test_an_unscored_baseline_is_named_as_such():
    metrics = {
        "model": score(5.0, baseline="baseline"),
        "baseline": score(None, status="insufficient_evidence"),
    }
    view = present_evaluation(record(metrics))
    assert view.baseline_comparison.reason == "baseline_unscored"
    assert "not scored" in view.verdict_text


def test_zero_baseline_error_with_a_model_error_says_the_model_did_worse():
    view = present_evaluation(record(compared(3.0, 0.0, reason="zero_baseline_mae")))
    assert view.baseline_comparison.reason == "zero_baseline_mae"
    assert view.baseline_comparison.relative_mae is None
    assert view.baseline_comparison.comparison == "model_higher_mae"
    assert view.verdict_text == (
        "On this forecast the model did worse than the seasonal baseline: "
        "average error 3 vs 0. The baseline had no error, so no ratio is shown."
    )


def test_zero_error_on_both_sides_says_they_matched():
    view = present_evaluation(record(compared(0.0, 0.0, reason="zero_baseline_mae")))
    assert view.baseline_comparison.comparison == "equal_mae"
    assert view.verdict_text == (
        "On this forecast the model matched the seasonal baseline: both had no "
        "error, so no ratio is shown."
    )


@pytest.mark.parametrize(
    ("model", "baseline", "unit", "expected"),
    [
        # Millions, with the unit: thousands separators, never scientific notation.
        (
            1432718.66,
            1806857.99,
            "downloads",
            "average error 1,432,719 downloads vs 1,806,858 downloads.",
        ),
        # Tens of thousands against a small error.
        (25000, 5, None, "average error 25,000 vs 5."),
        # Errors that round to the same whole number keep the decimals that tell them apart.
        (5.0001, 5.0, None, "average error 5.0001 vs 5.0000."),
        # Very small errors keep two significant figures.
        (0.00123, 0.00456, None, "average error 0.00123 vs 0.00456."),
        (0.00123, 0.00124, None, "average error 0.00123 vs 0.00124."),
        (0.4, 0.6, None, "average error 0.400 vs 0.600."),
    ],
)
def test_error_figures_are_grouped_and_stay_distinct(model, baseline, unit, expected):
    run_view = SimpleNamespace(
        primary_node_id=None,
        results={"model": SimpleNamespace(units=(unit, unit))},
    )
    view = present_evaluation(record(compared(model, baseline)), run_view)
    assert view.verdict_text.endswith(expected)
    assert "e+" not in view.verdict_text and "e-" not in view.verdict_text


def test_a_model_without_point_forecast_is_not_compared():
    metrics = {
        "model": score(None, baseline="baseline", reason="point_unavailable"),
        "baseline": score(5.0),
    }
    view = present_evaluation(record(metrics))
    assert view.baseline_comparison.reason == "point_unavailable"
    assert "no point forecast" in view.verdict_text


def test_a_pending_record_shows_no_comparison_even_if_one_node_is_scored():
    view = present_evaluation(record(compared(5.0, 25.0), status="pending"))
    assert view.baseline_comparison is None
    assert view.verdict_text.startswith("Evaluation pending")


def test_insufficient_evidence_is_not_described_as_a_result():
    metrics = {"model": score(None, status="insufficient_evidence")}
    view = present_evaluation(record(metrics, status="insufficient_evidence"))
    assert view.baseline_comparison is None
    assert view.verdict_text == "Not enough evidence to compare yet."


def test_a_run_without_a_model_node_is_not_compared():
    view = present_evaluation(record({"forecast": score(2.0)}))
    assert view.baseline_comparison is None
    assert view.verdict_text.startswith("This run has no model node")


def test_the_run_supplies_the_unit_of_the_errors():
    run_view = SimpleNamespace(
        primary_node_id=None,
        results={"model": SimpleNamespace(units=("units", "units"))},
    )
    view = present_evaluation(record(compared(5.0, 25.0)), run_view)
    assert view.verdict_text.endswith("average error 5 units vs 25 units.")


def test_mixed_units_are_not_named():
    run_view = SimpleNamespace(
        primary_node_id=None,
        results={"model": SimpleNamespace(units=("units", "pages"))},
    )
    view = present_evaluation(record(compared(5.0, 25.0)), run_view)
    assert view.verdict_text.endswith("average error 5 vs 25.")


def test_the_stored_record_is_unchanged_by_the_read():
    stored = record(compared(25.0, 5.0, relative=5.0))
    view = present_evaluation(stored)
    assert view.evaluation_id == stored.evaluation_id
    assert view.metrics == stored.metrics
    for key, value in stored.model_dump().items():
        assert view.model_dump()[key] == value, key


def test_a_record_scored_with_the_legacy_method_still_reads():
    issued, snapshot = run(), actuals()
    legacy = evaluate_run(issued, snapshot, graph(), scoring_version="v1")
    view = present_evaluation(legacy, issued)
    assert legacy.assumptions[0].startswith("evaluation=v1;")
    assert view.evaluation_id == legacy.evaluation_id
    assert view.baseline_comparison is not None
    assert view.baseline_comparison.baseline_node_id == "baseline"
    assert view.verdict_text.startswith("On this forecast the model did")


@pytest.mark.parametrize(
    ("comparison", "wording"),
    [
        ("model_lower_mae", "Lower error than the weekly seasonal baseline"),
        ("model_higher_mae", "Higher error than the weekly seasonal baseline"),
        ("equal_mae", "Same error as the weekly seasonal baseline"),
        ("unavailable", "No comparison is available"),
    ],
)
def test_the_backtest_headline_uses_the_receipt_wording(comparison, wording):
    assert headline("completed", comparison, 7) == wording


def test_the_backtest_headline_says_when_evidence_is_missing():
    assert (
        headline("insufficient_evidence", "model_lower_mae", 7)
        == "Not enough evidence to compare yet"
    )
