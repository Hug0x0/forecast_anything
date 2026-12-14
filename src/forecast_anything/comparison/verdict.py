"""Verdict over held-out origins that every successful model evaluated.

Rules, in order: the model or the simple seasonal rule with the lowest MAE in the
selection partition must also have the lowest MAE in the final partition. Ties
name no winner. Fewer than ten common origins in either held-out partition means
there is not enough evidence.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..backtesting.contracts import OriginOutcome
from ..providers.models import MODELS
from .contracts import MIN_COMMON_ORIGINS, MIN_MODELS

BASELINE = "seasonal_naive"
HELD_OUT = ("selection", "final")

TEXTS = {
    "lowest_error_confirmed": "{model} had the lowest error in both held-out periods.",
    "no_clear_winner": "No model was best in both held-out periods.",
    "baseline_best": "The simple seasonal rule had the lowest error in both held-out periods.",
    "insufficient_evidence": "There is not enough history to name a model.",
    "insufficient_models": "Fewer than two models could be measured, so there is no comparison.",
}


@dataclass(frozen=True)
class ModelOutcomes:
    """One successful model: its evaluated origin outcomes per partition."""

    model: str
    by_partition: dict[str, dict[int, OriginOutcome]]
    label: str | None = None  # the name of the provider that actually ran


def common_ordinals(models: list[ModelOutcomes], partition: str) -> frozenset[int]:
    """Origins evaluated by every model in this partition; empty when none ran."""
    if not models:
        return frozenset()
    sets = [
        {
            ordinal
            for ordinal, outcome in m.by_partition.get(partition, {}).items()
            if outcome.status == "evaluated"
        }
        for m in models
    ]
    return frozenset(set.intersection(*sets))


def weighted_mae(outcomes: list[OriginOutcome], field: str) -> float | None:
    """MAE over origins, each weighted by its matched cell count, as the backtest scores."""
    total = sum(o.matched_count for o in outcomes)
    if total == 0:
        return None
    return sum(getattr(o, field) * o.matched_count for o in outcomes) / total


def partition_metrics(
    models: list[ModelOutcomes], partition: str, ordinals: frozenset[int]
) -> dict[str, dict]:
    """Per model (and the baseline) on the common origins of one partition."""
    metrics: dict[str, dict] = {}
    for m in models:
        chosen = [m.by_partition[partition][i] for i in sorted(ordinals)]
        metrics[m.model] = {
            "model_mae": weighted_mae(chosen, "model_mae"),
            "baseline_mae": weighted_mae(chosen, "baseline_mae"),
        }
    if models and ordinals:
        reference = [models[0].by_partition[partition][i] for i in sorted(ordinals)]
        metrics[BASELINE] = {
            "model_mae": weighted_mae(reference, "baseline_mae"),
            "baseline_mae": None,
        }
    return metrics


def _best(values: dict[str, float | None]) -> str | None:
    """The unique lowest MAE, or None when there is no value or a tie."""
    scored = {name: value for name, value in values.items() if value is not None}
    if not scored:
        return None
    lowest = min(scored.values())
    winners = [name for name, value in scored.items() if value == lowest]
    return winners[0] if len(winners) == 1 else None


def decide(models: list[ModelOutcomes]) -> dict:
    """Return the verdict code, the winner (or None), and the sentence for it."""
    labels = {m.model: m.label for m in models if m.label}
    if len(models) < MIN_MODELS:
        return _result("insufficient_models", None)
    common = {p: common_ordinals(models, p) for p in HELD_OUT}
    if any(len(common[p]) < MIN_COMMON_ORIGINS for p in HELD_OUT):
        return _result("insufficient_evidence", None)
    selection = partition_metrics(models, "selection", common["selection"])
    final = partition_metrics(models, "final", common["final"])
    chosen = _best({name: v["model_mae"] for name, v in selection.items()})
    confirmed = _best({name: v["model_mae"] for name, v in final.items()})
    if chosen is None or chosen != confirmed:
        return _result("no_clear_winner", None)
    if chosen == BASELINE:
        return _result("baseline_best", None)
    return _result("lowest_error_confirmed", chosen, labels)


def _result(
    code: str, winner: str | None, labels: dict[str, str] | None = None
) -> dict:
    name = (labels or {}).get(winner or "") or (
        MODELS[winner].label if winner in MODELS else (winner or "")
    )
    text = TEXTS[code].format(model=name)
    return {"verdict": code, "winner": winner, "verdict_text": text}
