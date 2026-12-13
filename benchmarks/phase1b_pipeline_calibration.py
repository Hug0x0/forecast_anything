"""Development-tuned ACI applied to residual-corrected pipeline quantiles."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

import numpy as np

from forecast_anything.contracts import ForecastResult
from forecast_anything.evaluation.conformal import (
    ANCHORS,
    AdaptiveCQR,
    CalibrationCell,
    QuantileGrid,
    cqr_offsets,
    fit_scores,
    quantile_crps,
)

GAMMAS = (0.001, 0.003, 0.01, 0.03, 0.1)
MIN_MATURE_CELLS = 10
GRID = QuantileGrid(ANCHORS)
PIPELINES = {
    "timestral_28m": "timestral_28m_calibrated",
    "timestral_123m": "timestral_123m_calibrated",
    "ensemble_timestral_pair": "ensemble_timestral_pair_calibrated",
    "pipeline_timestral_28m_residual": "pipeline_timestral_28m_calibrated",
    "pipeline_timestral_123m_residual": "pipeline_timestral_123m_calibrated",
}


def _origin(row):
    return datetime.fromisoformat(row["origin"]).astimezone(UTC)


def _anchor_values(forecast, series_index, lead):
    if not forecast.quantiles:
        raise ValueError("pipeline calibration requires marginal quantiles")
    source = {float(level): matrix for level, matrix in forecast.quantiles.items()}
    levels = sorted(source)
    values = np.asarray(
        [source[level][series_index][lead] for level in levels], dtype=np.float64
    )
    return np.interp(ANCHORS, levels, values, left=values[0], right=values[-1])


def _cells(row, forecast):
    result = []
    for series_index, series_id in enumerate(forecast.series_ids):
        for lead, target in enumerate(forecast.timestamps):
            cell = CalibrationCell(
                row["split"],
                _origin(row),
                target,
                datetime.fromisoformat(
                    row["actual_available_at"][series_index][lead]
                ).astimezone(UTC),
                _anchor_values(forecast, series_index, lead),
                float(row["actual"][series_index][lead]),
                scale=_series_scale(row, series_id),
            )
            result.append((series_id, lead, cell))
    return result


def _series_scale(row, series_id):
    context = row.get("series_context", {}).get(series_id, {})
    value = context.get("history_scale", 1.0)
    return float(value) if value is not None and value > 0 else 1.0


def _group_rows(rows, variant):
    groups = defaultdict(list)
    for row in rows:
        forecast = row["derived_forecasts"].get(variant) or row.get(
            "forecasts", {}
        ).get(variant)
        if forecast is not None:
            groups[(row["domain"], row["horizon"])].append(row)
    for values in groups.values():
        values.sort(key=lambda row: (_origin(row), row["dataset"], row["series_ids"]))
    return groups


def _tune_gamma(rows, variant):
    dev = [row for row in rows if row["split"] == "exploration"]
    cell_rows = []
    by_series_lead = defaultdict(list)
    for row in dev:
        forecast = ForecastResult.model_validate(
            row["derived_forecasts"].get(variant) or row["forecasts"][variant]
        )
        current = _cells(row, forecast)
        cell_rows.append((row, forecast, current))
        for series_id, lead, cell in current:
            by_series_lead[(series_id, lead)].append(cell)
    calibration_keys = {
        key
        for key, history in by_series_lead.items()
        if any(
            sum(
                prior.origin < cell.origin
                and prior.available_at <= cell.origin
                and prior.split == "exploration"
                for prior in history
            )
            >= MIN_MATURE_CELLS
            for cell in history
        )
    }
    scores = {gamma: [] for gamma in GAMMAS}
    raw_scores = {gamma: [] for gamma in GAMMAS}
    for gamma in GAMMAS:
        engines = {}
        for row, forecast, current in cell_rows:
            cell_map = {(series_id, lead): cell for series_id, lead, cell in current}
            for series_index, series_id in enumerate(forecast.series_ids):
                for lead in range(len(forecast.timestamps)):
                    cell = cell_map[series_id, lead]
                    key = (series_id, lead)
                    engine = engines.get(key)
                    if engine is None:
                        history = by_series_lead[key]
                        eligible = [
                            value
                            for value in history
                            if value.origin < cell.origin
                            and value.available_at <= cell.origin
                            and value.split == "exploration"
                        ]
                        if len(eligible) < MIN_MATURE_CELLS:
                            continue
                        try:
                            initial = fit_scores(GRID, eligible, cell.origin)
                            cqr_offsets(initial)
                        except ValueError:
                            continue
                        engine = engines[key] = AdaptiveCQR(GRID, initial, gamma=gamma)
                    quantiles = _anchor_values(forecast, series_index, lead)
                    calibrated = engine.issue(cell.origin, quantiles)
                    engine.enqueue(cell, calibrated)
                    scale = _series_scale(row, series_id)
                    scores[gamma].append(
                        float(quantile_crps(ANCHORS, calibrated, cell.actual)) / scale
                    )
                    raw_scores[gamma].append(
                        float(quantile_crps(ANCHORS, quantiles, cell.actual)) / scale
                    )
    means = {
        gamma: float(np.mean(values)) for gamma, values in scores.items() if values
    }
    if not means:
        return 0.01, {
            "status": "fixed_insufficient_development",
            "crps": {},
            "raw_crps": None,
            "selected_crps": None,
        }
    selected = min(means, key=lambda gamma: (means[gamma], abs(gamma - 0.01)))
    return selected, {
        "status": "development_tuned",
        "selected_gamma": selected,
        "crps": {str(gamma): mean for gamma, mean in means.items()},
        "raw_crps": (
            float(np.mean(raw_scores[selected])) if raw_scores[selected] else None
        ),
        "selected_crps": means[selected],
        "scored_cells": len(scores[selected]),
        "calibration_keys": len(calibration_keys),
    }


def calibrate_pipeline_forecasts(rows):
    """Tune ACI gamma on exploration, then issue validation forecasts causally."""
    tuning = {}
    for residual_variant, calibrated_variant in PIPELINES.items():
        for group, group_rows in _group_rows(rows, residual_variant).items():
            dev_cells = defaultdict(list)
            for row in group_rows:
                if row["split"] != "exploration":
                    continue
                forecast = ForecastResult.model_validate(
                    row["derived_forecasts"].get(residual_variant)
                    or row["forecasts"][residual_variant]
                )
                for series_id, lead, cell in _cells(row, forecast):
                    dev_cells[(series_id, lead)].append(cell)
            gamma, details = _tune_gamma(group_rows, residual_variant)
            tuning[f"{calibrated_variant}:{group[0]}:{group[1]}"] = {
                "gamma": gamma,
                **details,
            }
            engines = {}
            selection = [row for row in group_rows if row["split"] == "selection"]
            for row in selection:
                forecast = ForecastResult.model_validate(
                    row["derived_forecasts"].get(residual_variant)
                    or row["forecasts"][residual_variant]
                )
                if details["status"] == "fixed_insufficient_development":
                    row["derived_forecasts"][calibrated_variant] = forecast.model_copy(
                        update={
                            "provider_id": calibrated_variant,
                            "provider_revision": f"{forecast.provider_revision};aci-v1",
                            "assumptions": (
                                *forecast.assumptions,
                                "ACI calibration; status=fixed_insufficient_development; "
                                "calibrated_cells=0; uncalibrated_cells=all",
                            ),
                        }
                    ).model_dump(mode="json")
                    continue
                source_levels = sorted(
                    (float(level), level) for level in forecast.quantiles
                )
                output = {level: [] for _, level in source_levels}
                skipped_cells = 0
                calibrated_cells = 0
                for series_index, series_id in enumerate(forecast.series_ids):
                    rows_by_lead = []
                    for lead, target in enumerate(forecast.timestamps):
                        origin = _origin(row)
                        key = (series_id, lead)
                        engine = engines.get(key)
                        quantiles = _anchor_values(forecast, series_index, lead)
                        if details["status"] == "fixed_insufficient_development":
                            rows_by_lead.append(
                                {
                                    level: float(
                                        forecast.quantiles[level][series_index][lead]
                                    )
                                    for _, level in source_levels
                                }
                            )
                            skipped_cells += 1
                            continue
                        if engine is None:
                            eligible = [
                                cell
                                for cell in dev_cells[key]
                                if cell.origin < origin
                                and cell.available_at <= origin
                                and cell.split == "exploration"
                            ]
                            if len(eligible) < MIN_MATURE_CELLS:
                                rows_by_lead.append(
                                    {
                                        level: float(
                                            forecast.quantiles[level][series_index][
                                                lead
                                            ]
                                        )
                                        for _, level in source_levels
                                    }
                                )
                                skipped_cells += 1
                                continue
                            try:
                                initial = fit_scores(GRID, eligible, origin)
                                cqr_offsets(initial)
                            except ValueError:
                                rows_by_lead.append(
                                    {
                                        level: float(
                                            forecast.quantiles[level][series_index][
                                                lead
                                            ]
                                        )
                                        for _, level in source_levels
                                    }
                                )
                                skipped_cells += 1
                                continue
                            engine = engines[key] = AdaptiveCQR(
                                GRID, initial, gamma=gamma
                            )
                        calibrated = engine.issue(origin, quantiles)
                        cell = CalibrationCell(
                            "selection",
                            origin,
                            target,
                            datetime.fromisoformat(
                                row["actual_available_at"][series_index][lead]
                            ).astimezone(UTC),
                            quantiles,
                            float(row["actual"][series_index][lead]),
                            scale=_series_scale(row, series_id),
                        )
                        engine.enqueue(cell, calibrated)
                        mapped = np.maximum.accumulate(
                            np.interp(
                                [level for level, _ in source_levels],
                                ANCHORS,
                                calibrated,
                            )
                        )
                        rows_by_lead.append(
                            {
                                level: float(value)
                                for (_, level), value in zip(
                                    source_levels, mapped, strict=True
                                )
                            }
                        )
                        calibrated_cells += 1
                    for _, level in source_levels:
                        output[level].append(
                            tuple(lead_values[level] for lead_values in rows_by_lead)
                        )
                quantiles = {
                    level: tuple(tuple(float(value) for value in row) for row in matrix)
                    for level, matrix in output.items()
                }
                row["derived_forecasts"][calibrated_variant] = forecast.model_copy(
                    update={
                        "provider_id": calibrated_variant,
                        "provider_revision": f"{forecast.provider_revision};aci-v1",
                        "quantiles": quantiles,
                        "assumptions": (
                            *forecast.assumptions,
                            f"ACI calibration; gamma={gamma:g}; "
                            f"status={details['status']}; calibrated_cells={calibrated_cells}; "
                            f"uncalibrated_cells={skipped_cells}",
                        ),
                    }
                ).model_dump(mode="json")
    return tuning
