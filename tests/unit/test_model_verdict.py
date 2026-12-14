"""Verdict rules on synthetic outcomes: the decision logic alone, no backtest run."""

from types import SimpleNamespace

from forecast_anything.comparison.verdict import ModelOutcomes, decide
from forecast_anything.contracts import DomainError  # noqa: F401


def outcome(partition, ordinal, model_mae, baseline_mae, status="evaluated", matched=4):
    return SimpleNamespace(
        partition=partition,
        ordinal=ordinal,
        status=status,
        matched_count=matched,
        model_mae=model_mae,
        baseline_mae=baseline_mae,
    )


def model(name, selection_mae, final_mae, *, count=12, baseline=2.0):
    by_partition = {"exploration": {}, "selection": {}, "final": {}}
    for ordinal in range(count):
        by_partition["selection"][ordinal] = outcome(
            "selection", ordinal, selection_mae, baseline
        )
        by_partition["final"][ordinal] = outcome("final", ordinal, final_mae, baseline)
    return ModelOutcomes(name, by_partition)


def test_lowest_error_in_both_held_out_periods_is_confirmed():
    decision = decide(
        [model("chronos_3_small", 1.0, 1.0), model("timesfm_2_5", 2.0, 2.0)]
    )
    assert decision["verdict"] == "lowest_error_confirmed"
    assert decision["winner"] == "chronos_3_small"
    assert (
        decision["verdict_text"]
        == "Chronos-3 Small had the lowest error in both held-out periods."
    )


def test_a_different_winner_per_period_names_no_model():
    decision = decide(
        [model("chronos_3_small", 1.0, 3.0), model("timesfm_2_5", 2.0, 1.0)]
    )
    assert decision["verdict"] == "no_clear_winner"
    assert decision["winner"] is None


def test_the_simple_rule_can_be_best_in_both_periods():
    decision = decide(
        [model("chronos_3_small", 3.0, 3.0), model("timesfm_2_5", 4.0, 4.0)]
    )
    assert decision["verdict"] == "baseline_best"
    assert decision["verdict_text"].startswith("The simple seasonal rule")


def test_a_tie_names_no_winner():
    decision = decide(
        [model("chronos_3_small", 1.0, 1.0), model("timesfm_2_5", 1.0, 1.0)]
    )
    assert decision["verdict"] == "no_clear_winner"


def test_fewer_than_ten_common_origins_is_insufficient_evidence():
    decision = decide(
        [
            model("chronos_3_small", 1.0, 1.0, count=9),
            model("timesfm_2_5", 2.0, 2.0, count=9),
        ]
    )
    assert decision["verdict"] == "insufficient_evidence"
    assert decision["verdict_text"] == "There is not enough history to name a model."


def test_only_origins_every_successful_model_evaluated_count():
    first = model("chronos_3_small", 1.0, 1.0, count=12)
    second = model("timesfm_2_5", 2.0, 2.0, count=12)
    for ordinal in range(3):
        second.by_partition["final"][ordinal] = outcome(
            "final", ordinal, 2.0, 2.0, status="failed"
        )
    # Nine common final origins: below the threshold even though 12 were planned.
    assert decide([first, second])["verdict"] == "insufficient_evidence"


def test_no_successful_model_is_insufficient_models():
    assert decide([])["verdict"] == "insufficient_models"


def test_a_single_measurable_model_is_not_a_comparison():
    decision = decide([model("chronos_3_small", 1.0, 1.0)])
    assert decision["verdict"] == "insufficient_models"
    assert decision["winner"] is None
    assert decision["verdict_text"] == (
        "Fewer than two models could be measured, so there is no comparison."
    )


def test_a_comparison_with_no_measurable_model_is_insufficient_models():
    assert decide([])["verdict"] == "insufficient_models"


def test_the_verdict_names_the_model_by_its_readable_label():
    decision = decide(
        [model("chronos_3_small", 1.0, 1.0), model("timesfm_2_5", 2.0, 2.0)]
    )
    assert (
        decision["verdict_text"]
        == "Chronos-3 Small had the lowest error in both held-out periods."
    )


def test_the_verdict_uses_the_label_of_the_model_that_ran(tmp_path):
    # review-2 A3: a 123M run must not be called "Timestral 28M" in the verdict.
    from forecast_anything.comparison.verdict import ModelOutcomes as Outcomes

    base = model("timestral", 1.0, 1.0)
    labelled = Outcomes("timestral", base.by_partition, label="Timestral 123M")
    other = model("timesfm_2_5", 2.0, 2.0)
    decision = decide([labelled, other])
    assert (
        decision["verdict_text"]
        == "Timestral 123M had the lowest error in both held-out periods."
    )
