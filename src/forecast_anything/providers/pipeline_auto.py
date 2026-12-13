"""Automatic selection among pipeline candidates, decided on development origins only.

Level 1: single Timestral members. Level 2: the 28M/123M pair and the calendar
covariate variants. Level 3: the full pipelines with 28M and with 123M. The choice
uses exploration origins, cells whose target is at or before the development
boundary, and the boundary-gated residual correction. Calibration is applied to the
chosen candidate only when it improves development CRPS.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from ..contracts import DomainError, ForecastRequest, ForecastResult
from ..evaluation.residual_correction import correct_forecast
from .ensemble_combine import combine_forecasts
from .ensemble_pair import PAIR_MEMBERS, PAIR_PROVIDER_ID, pair_forecast
from .pipeline_backtest import (
    PIPELINE_REVISION,
    _series_scales,
    build_development_outputs,
)
from .pipeline_calibration import calibrate_forecast, development_quantile_crps
from .pipeline_candidates import (
    DevRow,
    calibration_history,
    development_skeleton,
    member_rows,
    pair_rows,
    recombined_examples,
    scaled_losses,
)
from .pipeline_options import PipelineOptions
from .pipeline_selection import (
    CandidateScore,
    Challenge,
    SelectionDecision,
    choose_candidate,
)

TIMESTRAL_28M = "timestral_28m"
TIMESTRAL_123M = "timestral_123m"
CALENDAR_SUFFIX = "_calendar"
PAIR = PAIR_PROVIDER_ID
PIPELINE_28M = "pipeline_timestral_28m"
PIPELINE_123M = "pipeline_timestral_123m"
# The backtest steps one origin at a time, so the block length is the horizon.
DEVELOPMENT_STRIDE = 1


def calendar_member_name(base: str) -> str:
    return f"{base}{CALENDAR_SUFFIX}"


@dataclass(frozen=True)
class _Candidate:
    name: str
    level: int
    final: ForecastResult
    rows: list[DevRow]
    choice_gate: bool
    final_gate: bool
    gate_reasons: tuple[str, str]


@dataclass(frozen=True)
class _Evaluation:
    score: CandidateScore
    final: ForecastResult
    final_history: dict
    calibrated: bool
    residual_applied: bool
    gate_reasons: tuple[str, str]
    raw_crps: float | None
    calibrated_crps: float | None


def _boundary(skeleton: list[DevRow], as_of: datetime) -> datetime:
    for row in skeleton:
        if row["split"] == "selection":
            return row["origin"]
    return as_of


def _forecast_of(applied: bool) -> Callable[[DevRow], ForecastResult]:
    def select(row: DevRow) -> ForecastResult:
        return row["corrected"] if applied else row["base"]

    return select


def _member_candidate(
    name: str, level: int, forecasts: dict[str, ForecastResult], skeleton: list[DevRow]
) -> _Candidate:
    member = forecasts[name]
    return _Candidate(
        name=name,
        level=level,
        final=member,
        rows=member_rows(skeleton, name, member.units),
        choice_gate=False,
        final_gate=False,
        gate_reasons=("not_applicable", "not_applicable"),
    )


def _pair_candidate(
    request: ForecastRequest,
    options: PipelineOptions,
    forecasts: dict[str, ForecastResult],
    skeleton: list[DevRow],
) -> _Candidate:
    reference = forecasts[PAIR_MEMBERS[0]]
    scales = _series_scales(request, reference.series_ids, _as_of(request), options)
    final, _ = pair_forecast(
        {name: forecasts[name] for name in PAIR_MEMBERS},
        [row["example"] for row in skeleton if row["split"] == "exploration"],
        tuple(scales[series_id] for series_id in reference.series_ids),
    )
    return _Candidate(
        name=PAIR,
        level=2,
        final=final,
        rows=pair_rows(skeleton, reference.units),
        choice_gate=False,
        final_gate=False,
        gate_reasons=("not_applicable", "not_applicable"),
    )


def _pipeline_candidate(
    label: str,
    members: tuple[str, ...],
    request: ForecastRequest,
    options: PipelineOptions,
    forecasts: dict[str, ForecastResult],
    examples: list[dict],
) -> _Candidate:
    recombined = recombined_examples(
        request,
        examples,
        members,
        strategy=options.strategy,
        weight_scope=options.weight_scope,
    )
    (
        correction,
        features,
        scales,
        gate_final,
        gate_development,
        rows,
    ) = build_development_outputs(
        request,
        recombined,
        replace(options, members=members),
        forecasts[members[0]].timestamps,
    )
    base = combine_forecasts(
        {name: forecasts[name] for name in members},
        strategy=options.strategy,
        training_examples=examples,
        weight_scope=options.weight_scope,
        series_scales=scales,
        provider_id="pipeline",
        provider_revision=PIPELINE_REVISION,
    )
    final = base
    if correction is not None and gate_final["apply"]:
        final = correct_forecast(base, correction, features, scales)
    return _Candidate(
        name=label,
        level=3,
        final=final,
        rows=rows,
        choice_gate=bool(gate_development["apply"]),
        final_gate=bool(gate_final["apply"]),
        gate_reasons=(gate_final["reason"], gate_development["reason"]),
    )


def _as_of(request: ForecastRequest) -> datetime:
    return request.snapshot.as_of.astimezone(UTC)


def _candidates(
    request: ForecastRequest,
    options: PipelineOptions,
    forecasts: dict[str, ForecastResult],
    examples: list[dict],
    skeleton: list[DevRow],
) -> list[_Candidate]:
    found = [
        _member_candidate(base, 1, forecasts, skeleton)
        for base in (TIMESTRAL_28M, TIMESTRAL_123M)
        if base in forecasts
    ]
    for base in (TIMESTRAL_28M, TIMESTRAL_123M):
        name = calendar_member_name(base)
        if name in forecasts:
            found.append(_member_candidate(name, 2, forecasts, skeleton))
    if all(name in forecasts for name in PAIR_MEMBERS):
        found.append(_pair_candidate(request, options, forecasts, skeleton))
    without_123m = tuple(name for name in options.members if name != TIMESTRAL_123M)
    if without_123m:
        found.append(
            _pipeline_candidate(
                PIPELINE_28M, without_123m, request, options, forecasts, examples
            )
        )
    if TIMESTRAL_28M in without_123m and TIMESTRAL_123M in forecasts:
        with_123m = tuple(
            TIMESTRAL_123M if name == TIMESTRAL_28M else name for name in without_123m
        )
        found.append(
            _pipeline_candidate(
                PIPELINE_123M, with_123m, request, options, forecasts, examples
            )
        )
    return found


def _evaluate(
    candidate: _Candidate, options: PipelineOptions, boundary: datetime
) -> _Evaluation:
    choice_of = _forecast_of(candidate.choice_gate)
    final_of = _forecast_of(candidate.final_gate)
    choice_rows = [row for row in candidate.rows if row["split"] == "exploration"]
    losses = scaled_losses(choice_rows, choice_of, boundary)
    choice_history = calibration_history(choice_rows, choice_of)
    raw_crps = development_quantile_crps(choice_history, max_target=boundary)
    calibrated_crps = None
    if options.calibration != "none":
        calibrated_crps = development_quantile_crps(
            choice_history,
            method=options.calibration,
            gamma=options.aci_gamma,
            max_target=boundary,
        )
    calibrated = (
        calibrated_crps is not None
        and raw_crps is not None
        and calibrated_crps < raw_crps
    )
    return _Evaluation(
        score=CandidateScore(candidate.name, candidate.level, losses, raw_crps),
        final=candidate.final,
        final_history=calibration_history(candidate.rows, final_of),
        calibrated=calibrated,
        residual_applied=candidate.final_gate,
        gate_reasons=candidate.gate_reasons,
        raw_crps=raw_crps,
        calibrated_crps=calibrated_crps,
    )


def _fmt(value: float | None) -> str:
    return "None" if value is None else f"{value:.6g}"


def _challenges(decision: SelectionDecision) -> str:
    items: tuple[Challenge, ...] = decision.challenges
    if not items:
        return "none"
    return ",".join(
        f"{item.name}:level={item.level}:lower={_fmt(item.lower)}:"
        f"crps_ok={item.crps_ok}:replaced={item.replaced}:reason={item.reason}:"
        f"block_gains={'|'.join(_fmt(gain) for gain in item.block_gains)}:"
        f"recent_lower={_fmt(item.recent_lower)}"
        for item in items
    )


def select_pipeline_candidate(
    request: ForecastRequest,
    options: PipelineOptions,
    forecasts: dict[str, ForecastResult],
    examples: list[dict],
) -> tuple[ForecastResult, str]:
    """Return the chosen forecast and the decision record for the assumptions."""
    skeleton = development_skeleton(request, examples, options)
    boundary = _boundary(skeleton, _as_of(request))
    evaluations = {}
    for candidate in _candidates(request, options, forecasts, examples, skeleton):
        evaluations[candidate.name] = _evaluate(candidate, options, boundary)
    decision = choose_candidate(
        [item.score for item in evaluations.values()],
        horizon=request.horizon,
        stride=DEVELOPMENT_STRIDE,
    )
    if decision is None:
        raise DomainError("pipeline_candidates_unavailable", {})
    name = decision.chosen.name
    evaluation = evaluations[name]
    final = evaluation.final
    if evaluation.calibrated and final.quantiles is not None:
        final = calibrate_forecast(
            final,
            evaluation.final_history,
            method=options.calibration,
            gamma=options.aci_gamma,
            origin=_as_of(request),
        )
    scores = ",".join(
        f"{item.score.name}:mae={_fmt(item.score.mae)}:crps={_fmt(item.score.crps)}"
        for item in evaluations.values()
    )
    decision_text = (
        f"pipeline_auto_selection={name}; level={decision.chosen.level}; "
        f"rule=significance_consistent_blocks_then_crps; "
        f"development_split=exploration; development_boundary={boundary.isoformat()}; "
        f"development_origins={decision.origins}; reason={decision.reason}; "
        f"selection_reliability={decision.reliability}; "
        f"selection_reliability_reason={decision.reliability_reason}; "
        f"selection_blocks_won={decision.blocks_won}; "
        f"selection_runner_up={decision.runner_up}; "
        f"selection_margin_lower={_fmt(decision.margin_lower)}; "
        f"challenges={_challenges(decision)}; "
        f"candidate_scores={scores}; residual_applied={evaluation.residual_applied}; "
        f"residual_gate_final={evaluation.gate_reasons[0]}; "
        f"residual_gate_development={evaluation.gate_reasons[1]}; "
        f"calibration_applied={evaluation.calibrated}; "
        f"calibration_crps_raw={_fmt(evaluation.raw_crps)}; "
        f"calibration_crps_selected={_fmt(evaluation.calibrated_crps)}"
    )
    return final, decision_text
