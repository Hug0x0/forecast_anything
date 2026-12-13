"""Aligned forecast combination with scale-normalized simplex weights."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from math import isfinite
from statistics import median

import numpy as np

from ..contracts import ForecastResult, Matrix
from .ensemble_weights import WeightScope, tune_outlier_k, uniform_weights, weights_for

STRATEGIES = ("mean", "median", "error_weighted", "stacking")
ENSEMBLE_REVISION = "statistical-ensemble-scaled-dev-shrinkage-v3"


def require_point(result: ForecastResult) -> Matrix:
    """Return the point matrix, failing as indexing a missing matrix would."""
    if result.point is None:
        raise TypeError("forecast has no point matrix")
    return result.point


def quantile_lists(
    quantiles: Mapping[str, Matrix] | None,
) -> dict[str, list[list[float]]] | None:
    """Copy a quantile mapping into JSON-friendly nested lists."""
    if quantiles is None:
        return None
    return {level: [list(row) for row in quantiles[level]] for level in quantiles}


def combine_forecasts(  # noqa: C901 - predates the limit; split it when you change it
    forecasts: Mapping[str, ForecastResult],
    *,
    strategy: str,
    training_examples: Sequence[dict] = (),
    weight_scope: WeightScope = "series",
    series_scales: Sequence[float] | None = None,
    outlier_k: float | None = None,
    provider_id: str = "ensemble",
    provider_revision: str = ENSEMBLE_REVISION,
) -> ForecastResult:
    """Combine aligned forecasts; calibration records contain prior OOS runs only."""
    if strategy not in STRATEGIES:
        raise ValueError("unsupported ensemble strategy")
    if not isinstance(weight_scope, str) or weight_scope not in {"series", "global"}:
        raise ValueError("unsupported ensemble weight scope")
    if not forecasts:
        raise ValueError("ensemble requires at least one member")
    names = tuple(forecasts)
    members = tuple(forecasts.values())
    reference = members[0]
    point_matrices: list[Matrix] = []
    for member in members:
        if member.point is None:
            raise ValueError("ensemble members must provide point forecasts")
        point_matrices.append(member.point)
    reference_point = point_matrices[0]
    if any(
        member.series_ids != reference.series_ids
        or member.timestamps != reference.timestamps
        or member.units != reference.units
        or len(point) != len(reference_point)
        or any(len(row) != len(reference.timestamps) for row in point)
        for member, point in zip(members, point_matrices, strict=True)
    ):
        raise ValueError("ensemble members must share the same target calendar")

    scales = np.asarray(
        (1.0,) * len(reference.series_ids) if series_scales is None else series_scales,
        dtype=np.float64,
    )
    if (
        scales.shape != (len(reference.series_ids),)
        or not np.isfinite(scales).all()
        or (scales <= 0).any()
    ):
        raise ValueError("seasonal-naive scales must align with series")
    if outlier_k is not None and (not isfinite(outlier_k) or outlier_k <= 0):
        raise ValueError("outlier K must be finite and positive")
    selected_k = (
        outlier_k if outlier_k is not None else tune_outlier_k(training_examples, names)
    )

    output = []
    calibration_counts = []
    selected_shrinkages = []
    fallbacks = set()
    learned_weights: dict[tuple[int, int], tuple[np.ndarray, str | None]] = {}
    cell_weights: dict[tuple[int, int], np.ndarray] = {}
    cell_median_fallback: dict[tuple[int, int], bool] = {}
    excluded_counts = np.zeros(len(names), dtype=np.int64)
    excluded_cells = 0

    def get_weights(series_index: int, lead: int) -> tuple[np.ndarray, str | None]:
        if strategy in {"mean", "median"}:
            return uniform_weights(len(names)), None
        cache_series = series_index if weight_scope == "series" else 0
        key = (cache_series, lead)
        if key not in learned_weights:
            weights, count, fallback, shrinkage = weights_for(
                strategy,
                training_examples,
                names,
                reference.series_ids,
                series_index,
                lead,
                weight_scope,
            )
            learned_weights[key] = (weights, fallback)
            calibration_counts.append(count)
            selected_shrinkages.append(shrinkage)
            if fallback:
                fallbacks.add(fallback)
        return learned_weights[key]

    for series_index, _ in enumerate(reference.series_ids):
        row = []
        for lead in range(len(reference.timestamps)):
            values = np.asarray(
                [point[series_index][lead] for point in point_matrices],
                dtype=np.float64,
            )
            weights, fallback = get_weights(series_index, lead)
            keep = np.ones(len(names), dtype=bool)
            if selected_k is not None:
                center = float(np.median(values))
                keep = np.abs(values - center) <= selected_k * scales[series_index]
                if not keep.all():
                    excluded_cells += 1
                    excluded_counts += (~keep).astype(np.int64)
            active_values = values[keep]
            if not len(active_values):
                active_values = values
                keep[:] = True
            local_weights = np.asarray(weights, dtype=np.float64).copy()
            local_weights[~keep] = 0.0
            if local_weights.sum() > 0:
                local_weights /= local_weights.sum()
            else:
                local_weights = np.zeros(len(names), dtype=np.float64)
                local_weights[keep] = 1.0 / int(keep.sum())
            median_fallback = (
                strategy == "median" or fallback == "insufficient_history_median"
            )
            if median_fallback:
                value = float(median(active_values))
            else:
                value = float(values @ local_weights)
            if not isfinite(value):
                raise ValueError("ensemble produced a non-finite point")
            row.append(value)
            cell_weights[(series_index, lead)] = local_weights
            cell_median_fallback[(series_index, lead)] = median_fallback
        output.append(tuple(row))

    quantile_members = [
        index for index, member in enumerate(members) if member.quantiles is not None
    ]
    quantiles: dict[str, Matrix] | None = None
    if quantile_members:
        quantile_matrices = [
            matrix
            for index in quantile_members
            if (matrix := members[index].quantiles) is not None
        ]
        common_levels = set.intersection(*(set(matrix) for matrix in quantile_matrices))
        levels = sorted(common_levels, key=float)
        quantile_rows: dict[str, list[tuple[float, ...]]] = {
            level: [] for level in levels
        }
        for series_index, _ in enumerate(reference.series_ids):
            rows: dict[str, list[float]] = {level: [] for level in levels}
            for lead in range(len(reference.timestamps)):
                point_weights = cell_weights[(series_index, lead)]
                q_weights = point_weights[quantile_members]
                active_quantile_members = [
                    index
                    for index, member_index in enumerate(quantile_members)
                    if point_weights[member_index] > 0
                ]
                if q_weights.sum() <= 0:
                    q_weights = uniform_weights(len(quantile_members))
                else:
                    q_weights = q_weights / q_weights.sum()
                median_quantiles = cell_median_fallback[(series_index, lead)]
                point_values = np.asarray(
                    [
                        point_matrices[index][series_index][lead]
                        for index in quantile_members
                    ],
                    dtype=np.float64,
                )
                if median_quantiles and active_quantile_members:
                    quantile_point = float(
                        median(point_values[active_quantile_members])
                    )
                elif median_quantiles:
                    quantile_point = float(median(point_values))
                else:
                    quantile_point = float(point_values @ q_weights)
                shift = output[series_index][lead] - quantile_point
                raw_cell: list[float] = []
                for level in levels:
                    values = np.asarray(
                        [
                            matrix[level][series_index][lead]
                            for matrix in quantile_matrices
                        ],
                        dtype=np.float64,
                    )
                    if median_quantiles and active_quantile_members:
                        aggregate = median(values[active_quantile_members])
                    elif median_quantiles:
                        aggregate = median(values)
                    else:
                        aggregate = values @ q_weights
                    raw_cell.append(float(aggregate + shift))
                cell = np.maximum.accumulate(raw_cell)
                for level, value in zip(levels, cell, strict=True):
                    rows[level].append(value)
            for level in levels:
                quantile_rows[level].append(tuple(rows[level]))
        quantiles = {level: tuple(quantile_rows[level]) for level in levels} or None

    assumption = f"ensemble strategy={strategy}; members={','.join(names)}"
    if strategy in {"error_weighted", "stacking"}:
        assumption += (
            f"; weight_scope={weight_scope}; "
            f"calibration_origins={max(calibration_counts, default=0)}"
        )
        assumption += "; development_shrinkage=" + ",".join(
            f"{value:g}" for value in sorted(set(selected_shrinkages))
        )
    if fallbacks:
        assumption += f"; fallback={','.join(sorted(fallbacks))}"
    assumption += (
        f"; outlier_guard_k={selected_k:g}"
        if selected_k is not None
        else "; outlier_guard_k=disabled"
    )
    assumption += f"; excluded_cells={excluded_cells}"
    if excluded_cells:
        assumption += "; excluded_members=" + ",".join(
            f"{name}:{int(count)}"
            for name, count in zip(names, excluded_counts, strict=True)
            if count
        )
    return ForecastResult(
        provider_id=provider_id,
        provider_revision=provider_revision,
        series_ids=reference.series_ids,
        timestamps=reference.timestamps,
        units=reference.units,
        point=tuple(output),
        quantiles=quantiles,
        paths=None,
        sample_group_id=None,
        assumptions=(*reference.assumptions, assumption),
    )
