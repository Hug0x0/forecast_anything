"""Real Chronos-3 Small checks: run only when the model is prepared locally.

Enable with FORECAST_ANYTHING_REAL_MODELS=chronos_3_small. These tests never
download anything: they need the weights already in the Hugging Face cache.
"""

import os
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from forecast_anything.contracts import (
    ForecastRequest,
    Observation,
    Snapshot,
)
from forecast_anything.providers.chronos import QUANTILE_LEVELS, Chronos3Provider
from forecast_anything.providers.models import model_spec

REAL = set(filter(None, os.environ.get("FORECAST_ANYTHING_REAL_MODELS", "").split(",")))
pytestmark = pytest.mark.skipif(
    "chronos_3_small" not in REAL,
    reason="set FORECAST_ANYTHING_REAL_MODELS=chronos_3_small after `model prepare`",
)

T = datetime(2026, 10, 24, tzinfo=UTC)
TOLERANCE = 1e-5


def _history(values_by_series):
    observations = []
    for series, values in values_by_series.items():
        for i, value in enumerate(values):
            observations.append(
                Observation(
                    series_id=series,
                    event_time=T - timedelta(days=len(values) - i),
                    available_at=T,
                    revision="r",
                    value=value,
                    unit="count",
                )
            )
    return Snapshot(
        snapshot_id="real", as_of=T, observations=tuple(observations), assumptions=()
    )


def _request(values_by_series, horizon):
    return ForecastRequest(
        snapshot=_history(values_by_series),
        horizon=horizon,
        frequency="1d",
        known_future=None,
    )


@pytest.fixture(scope="module")
def provider():
    p = Chronos3Provider(model_spec("chronos_3_small"))
    p.prepare_model()  # verifies pinned code, digest and loads the local snapshot
    yield p
    p.release()


def _direct(provider, rows, horizon):
    """The library called directly on the same local snapshot, no adapter."""
    import torch
    from chronos import Chronos3Pipeline

    pipeline = Chronos3Pipeline.from_pretrained(
        str(provider._snapshot_path()), device_map="cpu", dtype=torch.float32
    )
    quantiles, _ = pipeline.predict_quantiles(
        [np.array(r) for r in rows],
        prediction_length=horizon,
        quantile_levels=list(QUANTILE_LEVELS),
        cross_learning=False,
    )
    return [
        np.asarray(q.detach().cpu().numpy() if hasattr(q, "detach") else q)[0]
        for q in quantiles
    ]


def test_adapter_matches_the_library_called_directly(provider):
    series = np.linspace(20.0, 40.0, 60) + np.sin(np.arange(60))
    result = provider.forecast(_request({"a": series.tolist()}, horizon=7))
    direct = _direct(provider, [series], horizon=7)[0]
    for column, level in enumerate(QUANTILE_LEVELS):
        adapter = np.asarray(result.quantiles[str(level)])[0]
        np.testing.assert_allclose(
            adapter, direct[:, column], atol=TOLERANCE, rtol=TOLERANCE
        )


def test_batch_of_series_equals_each_series_alone(provider):
    first = list(np.linspace(10.0, 30.0, 50))
    second = list(np.linspace(100.0, 80.0, 50) + 3.0)
    together = provider.forecast(_request({"a": first, "b": second}, horizon=5))
    alone_a = provider.forecast(_request({"a": first}, horizon=5))
    alone_b = provider.forecast(_request({"b": second}, horizon=5))
    np.testing.assert_allclose(
        np.asarray(together.quantiles["0.5"][0]),
        np.asarray(alone_a.quantiles["0.5"][0]),
        atol=TOLERANCE,
        rtol=TOLERANCE,
    )
    np.testing.assert_allclose(
        np.asarray(together.quantiles["0.5"][1]),
        np.asarray(alone_b.quantiles["0.5"][0]),
        atol=TOLERANCE,
        rtol=TOLERANCE,
    )


@pytest.mark.parametrize("horizon", [1, 128, 129, 366])
def test_horizons_give_finite_ordered_quantiles(provider, horizon):
    history = (np.arange(120, dtype=float) % 7) + 5.0
    result = provider.forecast(_request({"a": history.tolist()}, horizon=horizon))
    values = np.asarray([result.quantiles[str(q)][0] for q in QUANTILE_LEVELS])
    assert values.shape == (9, horizon)
    assert np.isfinite(values).all()
    assert (np.diff(values, axis=0) >= 0).all()


def test_gaps_inside_the_history_are_accepted(provider):
    history = [5.0, 6.0, None, 8.0, 9.0, None, 11.0, 12.0] * 6
    result = provider.forecast(_request({"a": history}, horizon=3))
    assert np.isfinite(np.asarray(result.quantiles["0.5"][0])).all()


def test_prepared_model_runs_with_the_network_disabled(provider, monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    history = (np.arange(60, dtype=float) % 5) + 2.0
    result = provider.forecast(_request({"a": history.tolist()}, horizon=4))
    assert np.isfinite(np.asarray(result.quantiles["0.5"][0])).all()
