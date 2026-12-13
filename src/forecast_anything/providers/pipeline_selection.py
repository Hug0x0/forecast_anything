"""Shared, development-only rule for choosing among pipeline candidates.

The product provider and the benchmark both call this rule, so the benchmark
measures the decision the product makes.

Candidates have a complexity level: 1 single models, 2 ensembles and covariate
variants, 3 full pipelines. The lowest-MAE level-1 candidate is the incumbent. A
candidate of a higher level replaces the incumbent only when all of these hold on
exploration origins: the paired block bootstrap gives a 95% lower bound above zero
for the relative MASE improvement; the improvement is positive in each of the
STABILITY_BLOCKS consecutive origin blocks; the same bootstrap lower bound on the
most recent block is not below RECENT_LOWER_FLOOR; and, when both have quantiles,
the raw CRPS is at most CRPS_TOLERANCE worse. With fewer than
MIN_DEVELOPMENT_ORIGINS origins, or fewer than MIN_BLOCK_ORIGINS per block, only
level 1 is used. Every decision also carries a reliability label.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..evaluation.paired_bootstrap import (
    BOOTSTRAP_SAMPLES,
    block_bootstrap,
    panel_improvement,
)
from ..evaluation.selection_stability import (
    MIN_BLOCK_ORIGINS,
    MIN_DEVELOPMENT_ORIGINS,
    STABILITY_BLOCKS,
    origin_blocks,
    reliability_level,
)

CRPS_TOLERANCE = 0.005
RECENT_LOWER_FLOOR = -CRPS_TOLERANCE
SELECTION_SEED = 20261119
LossKey = tuple[str, str]
PairedLosses = Mapping[str, Sequence[tuple[str, float, float]]]


@dataclass(frozen=True)
class CandidateScore:
    """Development losses for one candidate, keyed by (series, origin)."""

    name: str
    level: int
    losses: Mapping[LossKey, float]
    crps: float | None = None

    @property
    def mae(self) -> float | None:
        if not self.losses:
            return None
        return sum(self.losses.values()) / len(self.losses)


@dataclass(frozen=True)
class Challenge:
    """Outcome of one higher-level candidate tested against the incumbent."""

    name: str
    level: int
    lower: float | None
    crps_ok: bool
    replaced: bool
    reason: str
    block_gains: tuple[float | None, ...] = ()
    recent_lower: float | None = None


@dataclass(frozen=True)
class SelectionDecision:
    chosen: CandidateScore
    origins: int
    challenges: tuple[Challenge, ...]
    reason: str
    reliability: str = "low"
    reliability_reason: str = "not_assessed"
    blocks_won: int = 0
    runner_up: str | None = None
    margin_lower: float | None = None


def _mae(candidate: CandidateScore) -> float:
    value = candidate.mae
    return float("inf") if value is None else value


def _mean(losses: Mapping[LossKey, float], keys: Sequence[LossKey]) -> float:
    return sum(losses[key] for key in keys) / len(keys)


def _origins_of(candidates: Sequence[CandidateScore]) -> list[str]:
    return sorted({origin for item in candidates for _, origin in item.losses})


def _paired(challenger: CandidateScore, incumbent: CandidateScore) -> PairedLosses:
    paired: dict[str, list[tuple[str, float, float]]] = {}
    for (series, origin), loss in challenger.losses.items():
        reference = incumbent.losses.get((series, origin))
        if reference is not None:
            paired.setdefault(series, []).append((origin, loss, reference))
    for values in paired.values():
        values.sort(key=lambda item: item[0])
    return paired


def _restrict(paired: PairedLosses, block: frozenset[str]) -> dict:
    kept = {}
    for series, values in paired.items():
        selected = [item for item in values if item[0] in block]
        if selected:
            kept[series] = selected
    return kept


def _bootstrap_lower(
    paired: PairedLosses, *, horizon: int, stride: int
) -> float | None:
    if not paired:
        return None
    result = block_bootstrap(
        paired,
        horizon=horizon,
        stride=stride,
        seed=SELECTION_SEED,
        samples=BOOTSTRAP_SAMPLES,
    )
    return result["relative_skill_lower"]


def _block_gain(paired: PairedLosses, block: frozenset[str]) -> float | None:
    kept = _restrict(paired, block)
    if not kept:
        return None
    _, relative = panel_improvement([kept[series] for series in sorted(kept)])
    return relative


def _challenge(
    challenger: CandidateScore,
    incumbent: CandidateScore,
    *,
    horizon: int,
    stride: int,
    blocks: tuple[frozenset[str], ...],
) -> Challenge:
    paired = _paired(challenger, incumbent)
    lower = _bootstrap_lower(paired, horizon=horizon, stride=stride)
    crps_ok = True
    if challenger.crps is not None and incumbent.crps is not None:
        crps_ok = challenger.crps <= incumbent.crps * (1.0 + CRPS_TOLERANCE)
    gains = tuple(_block_gain(paired, block) for block in blocks)
    recent_lower = _bootstrap_lower(
        _restrict(paired, blocks[-1]), horizon=horizon, stride=stride
    )
    if lower is None or lower <= 0:
        reason = "bootstrap_lower_not_above_zero"
    elif not crps_ok:
        reason = "crps_worse_than_tolerance"
    elif any(gain is None or gain <= 0 for gain in gains):
        reason = "block_improvement_not_positive"
    elif recent_lower is None or recent_lower < RECENT_LOWER_FLOOR:
        reason = "recent_block_below_floor"
    else:
        reason = "significant_improvement"
    return Challenge(
        name=challenger.name,
        level=challenger.level,
        lower=lower,
        crps_ok=crps_ok,
        replaced=reason == "significant_improvement",
        reason=reason,
        block_gains=gains,
        recent_lower=recent_lower,
    )


def _blocks_won(
    chosen: CandidateScore,
    others: Sequence[CandidateScore],
    blocks: tuple[frozenset[str], ...],
    shared: Sequence[LossKey],
) -> int:
    """Count blocks where the chosen candidate has the lowest mean loss on shared keys."""
    won = 0
    for block in blocks:
        keys = [key for key in shared if key[1] in block]
        if not keys or not others:
            continue
        chosen_mean = _mean(chosen.losses, keys)
        if all(chosen_mean <= _mean(item.losses, keys) for item in others):
            won += 1
    return won


def _bootstrap_margin(
    chosen: CandidateScore,
    runner: CandidateScore | None,
    *,
    horizon: int,
    stride: int,
) -> float | None:
    if runner is None:
        return None
    return _bootstrap_lower(_paired(chosen, runner), horizon=horizon, stride=stride)


def _decision(
    chosen: CandidateScore,
    scored: Sequence[CandidateScore],
    origins_list: Sequence[str],
    challenges: tuple[Challenge, ...],
    reason: str,
    *,
    horizon: int,
    stride: int,
) -> SelectionDecision:
    others = [item for item in scored if item.name != chosen.name]
    runner = min(others, key=lambda item: (_mae(item), item.name)) if others else None
    blocks = origin_blocks(origins_list)
    shared = sorted(set.intersection(*(set(item.losses) for item in scored)))
    won = _blocks_won(chosen, others, blocks, shared)
    margin = _bootstrap_margin(chosen, runner, horizon=horizon, stride=stride)
    level, detail = reliability_level(
        origins=len(origins_list),
        blocks=len(blocks),
        blocks_won=won,
        has_runner_up=runner is not None,
        margin_lower=margin,
    )
    return SelectionDecision(
        chosen=chosen,
        origins=len(origins_list),
        challenges=challenges,
        reason=reason,
        reliability=level,
        reliability_reason=detail,
        blocks_won=won,
        runner_up=runner.name if runner is not None else None,
        margin_lower=margin,
    )


def choose_candidate(
    candidates: Sequence[CandidateScore], *, horizon: int, stride: int
) -> SelectionDecision | None:
    """Return the chosen candidate and the test record; None when nothing is scored."""
    indexed = [(index, item) for index, item in enumerate(candidates) if item.losses]
    if not indexed:
        return None
    base_level = min(item.level for _, item in indexed)
    base = [(index, item) for index, item in indexed if item.level == base_level]
    _, incumbent = min(base, key=lambda pair: (_mae(pair[1]), pair[0]))
    scored = [item for _, item in indexed]
    origins_list = _origins_of(scored)
    if len(origins_list) < MIN_DEVELOPMENT_ORIGINS:
        return _decision(
            incumbent,
            scored,
            origins_list,
            (),
            "fewer_than_8_origins",
            horizon=horizon,
            stride=stride,
        )
    if len(origins_list) < STABILITY_BLOCKS * MIN_BLOCK_ORIGINS:
        return _decision(
            incumbent,
            scored,
            origins_list,
            (),
            "fewer_than_4_origins_per_block",
            horizon=horizon,
            stride=stride,
        )
    blocks = origin_blocks(origins_list)
    higher = sorted(
        ((index, item) for index, item in indexed if item.level > base_level),
        key=lambda pair: (pair[1].level, _mae(pair[1]), pair[0]),
    )
    challenges = []
    for _, challenger in higher:
        outcome = _challenge(
            challenger, incumbent, horizon=horizon, stride=stride, blocks=blocks
        )
        challenges.append(outcome)
        if outcome.replaced:
            incumbent = challenger
    reason = (
        "replaced_by_significant_candidate"
        if incumbent.level > base_level
        else "simplest_level_kept"
    )
    return _decision(
        incumbent,
        scored,
        origins_list,
        tuple(challenges),
        reason,
        horizon=horizon,
        stride=stride,
    )


__all__ = [
    "CRPS_TOLERANCE",
    "MIN_BLOCK_ORIGINS",
    "MIN_DEVELOPMENT_ORIGINS",
    "RECENT_LOWER_FLOOR",
    "SELECTION_SEED",
    "CandidateScore",
    "Challenge",
    "SelectionDecision",
    "choose_candidate",
]
