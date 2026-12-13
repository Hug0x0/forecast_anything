"""Causal rolling development forecasts and residual correction fitting."""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

import numpy as np

from ..contracts import ForecastRequest, ForecastResult, Snapshot
from ..evaluation.conformal import ANCHORS
from ..evaluation.residual_correction import (
    Residual,
    RidgeCorrection,
    TrainingWindow,
    correct_forecast,
    fit_ridge,
    residual_safety_gate,
)
from ..evaluation.residual_features import (
    build_residual_feature_grid,
    seasonal_naive_scale,
)
from ..providers.base import frequency_step, observation_grid
from .pipeline_options import PipelineOptions, seasonal_period_for_frequency

PIPELINE_REVISION = "seasonal-timestral-scaled-ridge-aci-auto-v4"
MIN_DEVELOPMENT_ORIGINS = 10


def _origin(example: dict) -> datetime:
    return datetime.fromisoformat(example["origin"]).astimezone(UTC)


def development_split_index(count: int) -> int:
    """Index of the first selection-half origin among mature origins sorted by time."""
    return max(MIN_DEVELOPMENT_ORIGINS, count // 2)


def development_boundary(mature_examples: Sequence[dict], as_of: datetime) -> datetime:
    """As-of instant of the development choice: the first selection origin, else as_of."""
    ordered = sorted(mature_examples, key=_origin)
    index = development_split_index(len(ordered))
    if index < len(ordered):
        return _origin(ordered[index])
    return as_of.astimezone(UTC)


def known_future_at(
    request: ForecastRequest, origin: datetime, targets: Iterable[datetime]
) -> Snapshot | None:
    """Project only complete covariate grids that were available at an origin."""
    source = request.known_future
    if source is None:
        return None
    origin = origin.astimezone(UTC)
    target_set = {value.astimezone(UTC) for value in targets}
    selected = tuple(
        observation
        for observation in source.observations
        if observation.event_time.astimezone(UTC) in target_set
        and observation.available_at.astimezone(UTC) <= origin
    )
    groups: dict[str, set[datetime]] = {}
    for observation in selected:
        groups.setdefault(observation.series_id, set()).add(
            observation.event_time.astimezone(UTC)
        )
    if not groups or any(times != target_set for times in groups.values()):
        return None
    return Snapshot(
        snapshot_id=f"pipeline-known-{origin.isoformat()}",
        as_of=origin,
        observations=selected,
        assumptions=source.assumptions,
    )


def _features_for_origin(
    request: ForecastRequest,
    series_ids: tuple[str, ...],
    timestamps: tuple[datetime, ...],
    origin: datetime,
    residuals: Sequence[Residual],
    options: PipelineOptions,
    series_scales: dict[str, float],
) -> tuple[tuple[float, ...], ...]:
    history = tuple(
        observation
        for observation in request.snapshot.observations
        if observation.event_time.astimezone(UTC) <= origin
        and observation.available_at.astimezone(UTC) <= origin
    )
    known = None
    if request.known_future is not None:
        future = tuple(
            observation
            for observation in request.known_future.observations
            if observation.series_id in options.covariate_ids
            and observation.event_time.astimezone(UTC) in timestamps
            and observation.available_at.astimezone(UTC) <= origin
        )
        known = Snapshot(
            snapshot_id=f"pipeline-known-{origin.isoformat()}",
            as_of=origin,
            observations=future,
            assumptions=(),
        )
    step = frequency_step(request.frequency)
    residuals_by_series: dict[str, list] = {}
    for residual in residuals:
        residuals_by_series.setdefault(residual.series_id, []).append(residual)
    result: list = []
    for series_id in series_ids:
        result.extend(
            build_residual_feature_grid(
                history,
                series_id=series_id,
                origin=origin,
                targets=timestamps,
                step=step,
                residuals=residuals_by_series.get(series_id, ()),
                known_future=known,
                covariate_ids=options.covariate_ids,
                holiday_calendar=options.holiday_calendar,
                series_scale=series_scales[series_id],
                horizon=len(timestamps),
            )
        )
    return tuple(result)


def _series_scales(
    request: ForecastRequest,
    series_ids: tuple[str, ...],
    origin: datetime,
    options: PipelineOptions,
) -> dict[str, float]:
    declared = options.seasonal_period
    if declared is None:
        declared = next(
            (
                value.get("period")
                for value in options.member_options.values()
                if type(value.get("period")) is int and value["period"] > 0
            ),
            None,
        )
    period = seasonal_period_for_frequency(request.frequency, declared)
    step = frequency_step(request.frequency)
    return {
        series_id: seasonal_naive_scale(
            request.snapshot.observations,
            series_id=series_id,
            origin=origin,
            step=step,
            period=period,
        )
        for series_id in series_ids
    }


def _base_forecast(
    request: ForecastRequest, example: dict, units: tuple[str, ...]
) -> ForecastResult:
    origin = _origin(example)
    step = frequency_step(request.frequency)
    timestamps = tuple(origin + step * (index + 1) for index in range(request.horizon))
    quantiles = example["combined_quantiles"]
    return ForecastResult(
        provider_id="pipeline",
        provider_revision=PIPELINE_REVISION,
        series_ids=tuple(example["series_ids"]),
        timestamps=timestamps,
        units=units,
        point=tuple(
            tuple(float(value) for value in row) for row in example["combined"]
        ),
        quantiles=(
            {
                level: tuple(tuple(float(value) for value in row) for row in matrix)
                for level, matrix in quantiles.items()
            }
            if quantiles is not None
            else None
        ),
        paths=None,
        sample_group_id=None,
        assumptions=("causal rolling development forecast",),
    )


def _fallback_correction(feature_count: int) -> RidgeCorrection:
    return RidgeCorrection(
        center=np.zeros(feature_count),
        scale=np.ones(feature_count),
        coefficients=np.zeros(feature_count),
        intercept=0.0,
    )


def _quantile_cell(
    forecast: ForecastResult, series_index: int, lead: int
) -> np.ndarray:
    if forecast.quantiles is None or len(forecast.quantiles) < 2:
        raise ValueError("calibration requires marginal quantiles")
    levels = sorted((float(level) for level in forecast.quantiles), key=float)
    source = {float(level): matrix for level, matrix in forecast.quantiles.items()}
    values = np.asarray(
        [source[level][series_index][lead] for level in levels], dtype=np.float64
    )
    return np.interp(ANCHORS, levels, values, left=values[0], right=values[-1])


def build_development_outputs(
    request: ForecastRequest,
    examples: Sequence[dict],
    options: PipelineOptions,
    current_timestamps: tuple[datetime, ...],
) -> tuple[
    RidgeCorrection | None,
    tuple[tuple[float, ...], ...],
    tuple[float, ...],
    dict,
    dict,
    list[dict],
]:
    """Cross-fit the correction and return causal development rows with two gates.

    The final gate sees every origin available at as_of and decides the final
    forecast. The development gate sees only origins before the choice boundary,
    so candidate evidence cannot depend on selection-half actuals.
    """
    groups, _ = observation_grid(request.snapshot, request.frequency)
    series_ids = tuple(sorted(groups))
    units = tuple(groups[name][0].unit for name in series_ids)
    training_windows: list[TrainingWindow] = []
    residuals: list[Residual] = []
    development_outputs = []
    fit_candidate = options.auto_select or options.residual_correction
    mature_examples = sorted(examples, key=lambda item: item["origin"])
    split_index = development_split_index(len(mature_examples))
    for index, example in enumerate(mature_examples):
        origin = _origin(example)
        available_at = max(
            datetime.fromisoformat(value).astimezone(UTC)
            for row in example["actual_available_at"]
            for value in row
        )
        base = _base_forecast(request, example, units)
        scales_by_series = _series_scales(request, series_ids, origin, options)
        features = _features_for_origin(
            request,
            series_ids,
            base.timestamps,
            origin,
            residuals,
            options,
            scales_by_series,
        )
        errors = tuple(
            float(actual) - float(prediction)
            for actual_row, prediction_row in zip(
                example["actual"], example["combined"], strict=True
            )
            for actual, prediction in zip(actual_row, prediction_row, strict=True)
        )
        if fit_candidate:
            try:
                origin_correction = fit_ridge(
                    training_windows, cutoff=origin, alpha=options.residual_alpha
                )
            except ValueError:
                origin_correction = _fallback_correction(len(features[0]))
            corrected = correct_forecast(
                base,
                origin_correction,
                features,
                tuple(scales_by_series[key] for key in series_ids),
            )
        else:
            corrected = base
        development_outputs.append(
            {
                "split": "exploration" if index < split_index else "selection",
                "origin": origin,
                "base": base,
                "corrected": corrected,
                "example": example,
                "scales": tuple(scales_by_series[key] for key in series_ids),
            }
        )
        for series_index, series_id in enumerate(series_ids):
            for lead, target in enumerate(base.timestamps):
                actual = float(example["actual"][series_index][lead])
                cell_available = datetime.fromisoformat(
                    example["actual_available_at"][series_index][lead]
                ).astimezone(UTC)
                error = actual - float(example["combined"][series_index][lead])
                residuals.append(
                    Residual(series_id, origin, target, cell_available, error)
                )
        training_windows.append(
            TrainingWindow(
                split="exploration",
                origin=origin,
                available_at=available_at,
                features=features,
                errors=errors,
                scales=tuple(
                    scales_by_series[series_id]
                    for series_id in series_ids
                    for _ in base.timestamps
                ),
            )
        )
    current_origin = request.snapshot.as_of.astimezone(UTC)
    current_scales = _series_scales(request, series_ids, current_origin, options)
    current_features = _features_for_origin(
        request,
        series_ids,
        current_timestamps,
        current_origin,
        residuals,
        options,
        current_scales,
    )
    disabled = {
        "apply": False,
        "reason": "residual_candidate_disabled",
        "assessment_origins": 0,
        "required_origins": 5,
    }
    gate_final = (
        residual_safety_gate(
            training_windows, cutoff=current_origin, alpha=options.residual_alpha
        )
        if fit_candidate
        else disabled
    )
    boundary = development_boundary(mature_examples, current_origin)
    gate_development = (
        residual_safety_gate(
            training_windows, cutoff=boundary, alpha=options.residual_alpha
        )
        if fit_candidate
        else disabled
    )
    correction = None
    if gate_final["apply"] and current_features:
        try:
            correction = fit_ridge(
                training_windows, cutoff=current_origin, alpha=options.residual_alpha
            )
        except ValueError:
            correction = _fallback_correction(len(current_features[0]))
    return (
        correction,
        current_features,
        tuple(current_scales[key] for key in series_ids),
        gate_final,
        gate_development,
        development_outputs,
    )
