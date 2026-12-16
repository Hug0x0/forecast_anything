"""Real TimesFM 2.5 and Timestral 123M checks; they run only with the model prepared.

Enable with FORECAST_ANYTHING_REAL_MODELS=timesfm_2_5,timestral_123m. Nothing is
downloaded here: the weights must already be in the Hugging Face cache.
"""

import os
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from forecast_anything.contracts import ForecastRequest, Observation, Snapshot
from forecast_anything.providers.configuration import configured_providers

REAL = set(filter(None, os.environ.get("FORECAST_ANYTHING_REAL_MODELS", "").split(",")))
T = datetime(2026, 10, 24, tzinfo=UTC)
LEVELS = ("0.1", "0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9")


def _request(series, horizon):
    observations = tuple(
        Observation(
            series_id=name,
            event_time=T - timedelta(days=len(values) - i),
            available_at=T,
            revision="r",
            value=value,
            unit="count",
        )
        for name, values in series.items()
        for i, value in enumerate(values)
    )
    return ForecastRequest(
        snapshot=Snapshot(
            snapshot_id="real", as_of=T, observations=observations, assumptions=()
        ),
        horizon=horizon,
        frequency="1d",
        known_future=None,
    )


def _prepared(model_id):
    if model_id not in REAL:
        pytest.skip(f"set FORECAST_ANYTHING_REAL_MODELS={model_id}")
    provider = configured_providers()[model_id]
    provider.verify_cached_model()  # loads the local snapshot; never downloads
    return provider


@pytest.mark.parametrize("model_id", ["timesfm_2_5", "timestral_123m"])
@pytest.mark.parametrize("horizon", [1, 128, 129, 366])
def test_horizons_give_finite_ordered_quantiles(model_id, horizon):
    provider = _prepared(model_id)
    history = [float(v) for v in (np.arange(120) % 7) + 5.0]
    result = provider.forecast(_request({"a": history}, horizon))
    values = np.asarray([result.quantiles[level][0] for level in LEVELS])
    assert values.shape == (9, horizon)
    assert np.isfinite(values).all()
    assert (np.diff(values, axis=0) >= 0).all()


@pytest.mark.parametrize("model_id", ["timesfm_2_5", "timestral_123m"])
def test_short_history_and_inner_gaps_give_finite_values(model_id):
    provider = _prepared(model_id)
    result = provider.forecast(
        _request({"a": [5.0, 6.0, None, 8.0, 9.0, None, 11.0, 12.0]}, 3)
    )
    assert np.isfinite(np.asarray(result.quantiles["0.5"][0])).all()


@pytest.mark.parametrize("model_id", ["timesfm_2_5"])
def test_several_series_together_equal_each_alone(model_id):
    provider = _prepared(model_id)
    first = [float(v) for v in np.linspace(10.0, 30.0, 50)]
    second = [float(v) for v in np.linspace(100.0, 80.0, 50) + 3.0]
    together = provider.forecast(_request({"a": first, "b": second}, 5))
    alone_a = provider.forecast(_request({"a": first}, 5))
    alone_b = provider.forecast(_request({"b": second}, 5))
    np.testing.assert_allclose(
        together.quantiles["0.5"][0], alone_a.quantiles["0.5"][0], atol=1e-5, rtol=1e-5
    )
    np.testing.assert_allclose(
        together.quantiles["0.5"][1], alone_b.quantiles["0.5"][0], atol=1e-5, rtol=1e-5
    )
