"""Phase 7 scores: sample CRPS, central coverage, Wilson intervals, Brier, baselines.

The sample CRPS uses E|X - y| - 0.5 E|X - X'| with the sorted closed form for the
pairwise term. The same estimator scores JOINT, B1 and B2, so the comparison is fair.
"""

from __future__ import annotations

import math

import numpy as np

COVERAGE_LEVELS = (0.5, 0.8, 0.9)
WILSON_Z = 1.959963984540054


def crps_sample(samples, observation: float) -> float:
    """Sample CRPS of one scalar observation."""
    values = np.sort(np.asarray(samples, dtype=np.float64))
    count = values.size
    if count == 0:
        raise ValueError("samples must be non-empty")
    absolute = float(np.mean(np.abs(values - observation)))
    ranks = np.arange(1, count + 1, dtype=np.float64)
    mean_pairwise = 2.0 * float(np.sum((2.0 * ranks - count - 1.0) * values)) / count**2
    return absolute - 0.5 * mean_pairwise


def central_hits(samples, observation: float) -> dict[float, bool]:
    """Whether the observation lies in each central sample interval."""
    hits = {}
    for level in COVERAGE_LEVELS:
        lower, upper = np.quantile(samples, [0.5 - level / 2, 0.5 + level / 2])
        hits[level] = bool(lower <= observation <= upper)
    return hits


def wilson_interval(hits: int, count: int) -> tuple[float | None, float | None]:
    """95% Wilson score interval for a binomial proportion."""
    if count == 0:
        return None, None
    proportion = hits / count
    denominator = 1.0 + WILSON_Z**2 / count
    centre = (proportion + WILSON_Z**2 / (2 * count)) / denominator
    half = (
        WILSON_Z
        * math.sqrt(
            proportion * (1 - proportion) / count + WILSON_Z**2 / (4 * count**2)
        )
        / denominator
    )
    return centre - half, centre + half


def window_peak(daily_totals) -> np.ndarray:
    """Maximum over the window for each sample; daily_totals has shape (samples, steps)."""
    return np.max(np.asarray(daily_totals, dtype=np.float64), axis=-1)


def event_probability(samples_by_series, threshold: float) -> float:
    """Share of samples whose window maximum of the daily total exceeds the threshold."""
    daily = np.asarray(samples_by_series, dtype=np.float64).sum(axis=1)
    return float(np.mean(window_peak(daily) > threshold))


def brier(probability: float, outcome: int) -> float:
    return (probability - outcome) ** 2


def comonotone_samples(grid_levels, grid, samples: int) -> np.ndarray:
    """B1: the same stratified level in every cell, so quantiles add (comonotone)."""
    from forecast_anything.uncertainty.joint_dependence import comonotone_uniforms
    from forecast_anything.uncertainty.joint_marginals import inverse_cdf, monotone_grid

    uniforms = comonotone_uniforms(samples, grid.shape[0])
    return inverse_cdf(grid_levels, monotone_grid(grid), uniforms)


def independent_samples(grid_levels, grid, samples: int, rng) -> np.ndarray:
    """B2: independent draws per cell, from the same marginals and generator family."""
    from forecast_anything.uncertainty.joint_dependence import independent_uniforms
    from forecast_anything.uncertainty.joint_marginals import inverse_cdf, monotone_grid

    uniforms = independent_uniforms(samples, grid.shape[0], rng)
    return inverse_cdf(grid_levels, monotone_grid(grid), uniforms)
