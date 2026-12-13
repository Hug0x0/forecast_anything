from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from forecast_anything.contracts import ForecastResult
from forecast_anything.providers.ensemble import combine_forecasts
from forecast_anything.providers.ensemble_weights import (
    STACKING_SHRINKAGE_GRID,
    simplex_stacking_weights,
    training_cells,
    tune_stacking_shrinkage,
)

ORIGIN = datetime(2026, 11, 1, tzinfo=UTC)


def test_simplex_stacking_is_deterministic_and_shrinks_toward_uniform():
    predictions = np.asarray([[0.0, 10.0], [0.0, 8.0]])
    actuals = np.asarray([0.0, 0.0])

    sparse = simplex_stacking_weights(predictions, actuals, shrinkage=2.0)
    supported = simplex_stacking_weights(predictions, actuals, shrinkage=0.01)
    repeated = simplex_stacking_weights(predictions, actuals, shrinkage=2.0)

    assert sparse == pytest.approx(repeated)
    assert np.isfinite(sparse).all()
    assert (sparse >= 0).all()
    assert sparse.sum() == pytest.approx(1.0)
    assert abs(sparse[0] - 0.5) < abs(supported[0] - 0.5)


def _forecast(provider, series_ids, points):
    return ForecastResult(
        provider_id=provider,
        provider_revision="fixture-v1",
        series_ids=tuple(series_ids),
        timestamps=(ORIGIN + timedelta(days=1),),
        units=("count",) * len(series_ids),
        point=tuple((float(value),) for value in points),
        quantiles=None,
        paths=None,
        sample_group_id=None,
        assumptions=("synthetic fixture",),
    )


def _example(series_ids, predictions, actual):
    return {
        "series_ids": list(series_ids),
        "predictions": {
            name: [[float(value)] for value in values]
            for name, values in predictions.items()
        },
        "actual": [[float(value)] for value in actual],
    }


def test_error_weighted_weights_shrink_toward_equal_with_fewer_examples():
    forecasts = {
        "a": _forecast("a", ("one",), (10.0,)),
        "b": _forecast("b", ("one",), (0.0,)),
    }
    one = [_example(("one",), {"a": (0,), "b": (10,)}, (0,))]
    many = one * 30

    sparse = combine_forecasts(
        forecasts, strategy="error_weighted", training_examples=one
    )
    supported = combine_forecasts(
        forecasts, strategy="error_weighted", training_examples=many
    )

    assert abs(sparse.point[0][0] - 5.0) < abs(supported.point[0][0] - 5.0)


def test_global_scope_shares_weights_across_series_for_the_same_lead():
    forecasts = {
        "a": _forecast("a", ("left", "right"), (0.0, 10.0)),
        "b": _forecast("b", ("left", "right"), (10.0, 0.0)),
    }
    example = _example(("left", "right"), {"a": (0, 10), "b": (10, 0)}, (0, 0))

    pooled = combine_forecasts(
        forecasts,
        strategy="error_weighted",
        training_examples=[example] * 8,
        weight_scope="global",
    )
    per_series = combine_forecasts(
        forecasts,
        strategy="error_weighted",
        training_examples=[example] * 8,
        weight_scope="series",
    )

    assert tuple(row[0] for row in pooled.point) == pytest.approx((5.0, 5.0))
    assert tuple(row[0] for row in per_series.point) == pytest.approx((1.0, 1.0))


def test_global_scope_pools_training_examples_from_other_series():
    forecasts = {
        "a": _forecast("a", ("current",), (10.0,)),
        "b": _forecast("b", ("current",), (0.0,)),
    }
    other_series = _example(("other",), {"a": (0,), "b": (10,)}, (0,))

    pooled = combine_forecasts(
        forecasts,
        strategy="error_weighted",
        training_examples=[other_series] * 5,
        weight_scope="global",
    )
    per_series = combine_forecasts(
        forecasts,
        strategy="error_weighted",
        training_examples=[other_series],
        weight_scope="series",
    )

    assert pooled.point[0][0] > per_series.point[0][0]
    assert per_series.point[0][0] == pytest.approx(5.0)


def test_global_training_cells_normalize_each_series_by_its_mae_scale():
    example = {
        "series_ids": ["small", "large"],
        "series_scales": [50.0, 50_000.0],
        "predictions": {
            "a": [[100.0], [100_000.0]],
            "b": [[200.0], [200_000.0]],
        },
        "actual": [[150.0], [150_000.0]],
    }

    predictions, actuals = training_cells(
        [example], ("a", "b"), ("small", "large"), 0, 0, "global"
    )

    np.testing.assert_allclose(predictions, ((2.0, 4.0), (2.0, 4.0)))
    np.testing.assert_allclose(actuals, (3.0, 3.0))


def test_stacking_shrinkage_is_selected_from_chronological_development_examples():
    examples = [
        {
            "origin": (date(2026, 1, 1) + timedelta(days=index)).isoformat(),
            "series_ids": ["series"],
            "series_scales": [50.0],
            "predictions": {
                "a": [[float(index % 2)]],
                "b": [[float(1 - index % 2)]],
            },
            "actual": [[float(index % 2)]],
        }
        for index in range(8)
    ]

    selected = tune_stacking_shrinkage(
        examples, ("a", "b"), ("series",), 0, 0, "global"
    )

    assert selected in STACKING_SHRINKAGE_GRID


def test_insufficient_weight_history_uses_timestral_primary_or_member_median():
    with_timestral = {
        "timestral_28m": _forecast("timestral_28m", ("one",), (2.0,)),
        "ets": _forecast("ets", ("one",), (10.0,)),
    }
    primary = combine_forecasts(with_timestral, strategy="stacking")
    assert primary.point == ((2.0,),)
    assert "fallback=insufficient_history_primary" in primary.assumptions[-1]

    without_timestral = {
        "ets": _forecast("ets", ("one",), (2.0,)),
        "theta": _forecast("theta", ("one",), (6.0,)),
        "autoarima": _forecast("autoarima", ("one",), (1_000.0,)),
    }
    median_fallback = combine_forecasts(without_timestral, strategy="stacking")
    assert median_fallback.point == ((6.0,),)
    assert "fallback=insufficient_history_median" in median_fallback.assumptions[-1]


def test_outlier_guard_excludes_exploding_member_by_seasonal_scale():
    forecasts = {
        "a": _forecast("a", ("one",), (5.0,)),
        "b": _forecast("b", ("one",), (6.0,)),
        "spike": _forecast("spike", ("one",), (1_000_000.0,)),
    }

    result = combine_forecasts(
        forecasts,
        strategy="mean",
        series_scales=(10.0,),
        outlier_k=3.0,
    )

    assert result.point[0][0] == pytest.approx(5.5)
    assert "excluded_cells=1" in result.assumptions[-1]
    assert "spike:1" in result.assumptions[-1]
