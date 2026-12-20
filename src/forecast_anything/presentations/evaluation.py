"""Read-time verdict on one recorded evaluation, against its seasonal baseline.

The stored record and its identifier never change. The comparison and its
wording are derived when the record is read, from facts the record already holds
plus the issued run for units, so records written before this module still read.
"""

from __future__ import annotations

from math import floor, log10
from typing import Literal

from ..contracts import Contract, EvaluationRecord, Identifier, RunRecord

Comparison = Literal["model_lower_mae", "model_higher_mae", "equal_mae", "unavailable"]
ComparisonReason = Literal[
    "no_baseline_recorded",
    "baseline_unscored",
    "point_unavailable",
    "zero_baseline_mae",
    "ratio_unrepresentable",
]
_STORED_REASONS: frozenset[str] = frozenset(
    {"point_unavailable", "zero_baseline_mae", "ratio_unrepresentable"}
)


class BaselineComparison(Contract):
    primary_node_id: Identifier
    baseline_node_id: Identifier | None
    model_mae: float | None
    baseline_mae: float | None
    relative_mae: float | None
    comparison: Comparison
    reason: ComparisonReason | None


class EvaluationView(EvaluationRecord):
    baseline_comparison: BaselineComparison | None
    verdict_text: str


def present_evaluation(
    record: EvaluationRecord, run: RunRecord | None = None
) -> EvaluationView:
    primary = _primary_node(record, run)
    score = record.metrics.get(primary) if primary is not None else None
    # A partly evaluated record shows no comparison: the verdict says why.
    comparison = (
        _comparison(primary, score, record.metrics)
        if record.status == "evaluated"
        and primary is not None
        and score is not None
        and score.get("status") == "evaluated"
        else None
    )
    return EvaluationView(
        **record.model_dump(),
        baseline_comparison=comparison,
        verdict_text=_verdict(record, primary, comparison, _units(run, primary)),
    )


def _primary_node(record: EvaluationRecord, run: RunRecord | None) -> str | None:
    # The run's designated node; otherwise the forecast presentation's usual name.
    if run is not None and run.primary_node_id is not None:
        return run.primary_node_id
    return "model" if "model" in record.metrics else None


def _comparison(primary: str, score: dict, metrics: dict) -> BaselineComparison:
    model_mae = score.get("mae")
    baseline_id = score.get("baseline_node_id")
    if "baseline_node_id" not in score or baseline_id is None:
        return BaselineComparison(
            primary_node_id=primary,
            baseline_node_id=None,
            model_mae=model_mae,
            baseline_mae=None,
            relative_mae=None,
            comparison="unavailable",
            reason="no_baseline_recorded",
        )
    baseline_mae = metrics.get(baseline_id, {}).get("mae")
    comparison: Comparison = "unavailable"
    if model_mae is not None and baseline_mae is not None:
        if model_mae < baseline_mae:
            comparison = "model_lower_mae"
        elif model_mae > baseline_mae:
            comparison = "model_higher_mae"
        else:
            comparison = "equal_mae"
    stored_reason = score.get("relative_mae_reason")
    reason: ComparisonReason | None = None
    if baseline_mae is None:
        reason = "baseline_unscored"
    elif stored_reason in _STORED_REASONS:
        reason = stored_reason
    return BaselineComparison(
        primary_node_id=primary,
        baseline_node_id=baseline_id,
        model_mae=model_mae,
        baseline_mae=baseline_mae,
        relative_mae=score.get("relative_mae"),
        comparison=comparison,
        reason=reason,
    )


def _units(run: RunRecord | None, primary: str | None) -> str | None:
    if run is None or primary is None or primary not in run.results:
        return None
    units = set(run.results[primary].units)
    return units.pop() if len(units) == 1 else None


_MAX_DECIMALS = 12


def _grouped(value: float, decimals: int) -> str:
    # Thousands separators and fixed notation: never 1.433e+06.
    return f"{value:,.{decimals}f}"


def _first_decimals(smaller: float) -> int:
    """Whole numbers for errors of one or more; two significant figures below one."""
    if smaller >= 1 or smaller <= 0:
        return 0
    return min(_MAX_DECIMALS, 2 - floor(log10(smaller)))


def _error_pair(model: float, baseline: float, unit: str | None) -> str:
    """Both errors, with the fewest decimals that keep different errors distinct."""
    decimals = _first_decimals(min(abs(model), abs(baseline)))
    while (
        decimals < _MAX_DECIMALS
        and model != baseline
        and _grouped(model, decimals) == _grouped(baseline, decimals)
    ):
        decimals += 1
    suffix = f" {unit}" if unit else ""
    return (
        f"{_grouped(model, decimals)}{suffix} vs {_grouped(baseline, decimals)}{suffix}"
    )


def _verdict(
    record: EvaluationRecord,
    primary: str | None,
    comparison: BaselineComparison | None,
    unit: str | None,
) -> str:
    if record.status == "pending":
        return "Evaluation pending: not every target has arrived yet, so there is no comparison."
    if primary is None:
        return "This run has no model node, so no baseline comparison is made."
    if comparison is None:
        return "Not enough evidence to compare yet."
    if comparison.reason == "no_baseline_recorded":
        return "No seasonal baseline was recorded for this forecast, so there is no comparison."
    if comparison.model_mae is None:
        return "The model gave no point forecast, so it cannot be compared with the seasonal baseline."
    if comparison.baseline_mae is None:
        return "The seasonal baseline was not scored on this forecast, so there is no comparison."
    if comparison.reason == "zero_baseline_mae":
        # The baseline had no error, so there is no ratio; the direction still counts.
        if comparison.model_mae == 0:
            return (
                "On this forecast the model matched the seasonal baseline: both had "
                "no error, so no ratio is shown."
            )
        errors = _error_pair(comparison.model_mae, comparison.baseline_mae, unit)
        return (
            "On this forecast the model did worse than the seasonal baseline: "
            f"average error {errors}. The baseline had no error, so no ratio is shown."
        )
    errors = _error_pair(comparison.model_mae, comparison.baseline_mae, unit)
    if comparison.comparison == "model_lower_mae":
        return f"On this forecast the model did better than the seasonal baseline: average error {errors}."
    if comparison.comparison == "model_higher_mae":
        return f"On this forecast the model did worse than the seasonal baseline: average error {errors}."
    if comparison.comparison == "equal_mae":
        return f"On this forecast the model matched the seasonal baseline: average error {errors}."
    return "No comparison is available for this forecast."
