"""Chronos-3 adapter: one series per call, cross-learning off, pinned package and cache."""

import sys
from types import SimpleNamespace
from typing import ClassVar

import numpy as np
import pytest
from model_adapter_fixtures import (
    fake_distribution,
    fake_torch,
    install_snapshot,
    request,
)

from forecast_anything.contracts import DomainError
from forecast_anything.providers.chronos import Chronos3Provider
from forecast_anything.providers.models import model_spec

SPEC = model_spec("chronos_3_small")


class FakeTensor:
    def __init__(self, array):
        self._array = np.asarray(array, dtype=np.float32)

    def detach(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self._array


class FakePipeline:
    loads: ClassVar[list] = []
    calls: ClassVar[list] = []

    @classmethod
    def from_pretrained(cls, path, *, device_map, dtype):
        assert device_map == "cpu" and dtype == "float32"
        cls.loads.append(path)
        return cls()

    def predict_quantiles(
        self, inputs, prediction_length, quantile_levels, cross_learning
    ):
        assert cross_learning is False, "cross-learning must stay off"
        assert len(inputs) == 1, "each series is forecast on its own"
        self.calls.append(
            (np.array(inputs[0]), prediction_length, tuple(quantile_levels))
        )
        h, q = prediction_length, len(quantile_levels)
        base = np.arange(h * q, dtype=np.float32).reshape(1, h, q) + float(
            inputs[0][0] or 0
        )
        return [FakeTensor(base)], [FakeTensor(base[..., 4])]


@pytest.fixture
def chronos(monkeypatch, tmp_path):
    FakePipeline.loads, FakePipeline.calls = [], []
    install_snapshot(monkeypatch, tmp_path, SPEC.checkpoint, SPEC.revision)
    fake_distribution(monkeypatch, "chronos-forecasting", "3.0.0")
    fake_torch(monkeypatch)
    monkeypatch.setitem(
        sys.modules, "chronos", SimpleNamespace(Chronos3Pipeline=FakePipeline)
    )
    return Chronos3Provider(SPEC)


def test_forecast_returns_point_and_quantiles_per_series(chronos):
    result = chronos.forecast(request(horizon=2))

    assert result.series_ids == ("a", "b")
    assert len(result.quantiles) == 9
    assert set(result.quantiles) == {
        "0.1",
        "0.2",
        "0.3",
        "0.4",
        "0.5",
        "0.6",
        "0.7",
        "0.8",
        "0.9",
    }
    assert result.point == result.quantiles["0.5"]
    assert result.provider_id == "chronos_3_small"
    assert result.paths is None and result.sample_group_id is None
    assert any(
        "chronos-3-small" in a and "cross-learning off" in a for a in result.assumptions
    )


def test_each_series_is_predicted_alone_with_missing_values_kept(chronos):
    chronos.forecast(request(horizon=3))

    assert len(FakePipeline.calls) == 2  # one call per series
    assert all(call[1] == 3 for call in FakePipeline.calls)
    assert any(np.isnan(call[0]).any() for call in FakePipeline.calls)


def test_cross_learning_is_disabled_on_every_call(chronos):
    # The fake asserts cross_learning is False on each call, so a regression fails here.
    chronos.forecast(request())
    assert len(FakePipeline.calls) == 2


def test_provider_revision_names_checkpoint_weights_and_code(chronos):
    revision = chronos.capabilities().provider_revision
    assert revision.startswith(
        f"{SPEC.checkpoint}@{SPEC.revision};code=chronos-forecasting==3.0.0"
    )
    assert "cross_learning=False" in revision


def test_known_future_is_not_supported(chronos):
    r = request()
    r.known_future = r.snapshot
    with pytest.raises(DomainError, match="unsupported_known_future"):
        chronos.forecast(r)
    assert FakePipeline.loads == []


def test_missing_package_is_reported_before_any_load(chronos, monkeypatch):
    fake_distribution(monkeypatch, "chronos-forecasting", None)
    assert chronos.check_model()["status"] == "missing_dependency"
    with pytest.raises(DomainError, match="missing_model_dependency"):
        chronos.forecast(request())
    assert FakePipeline.loads == []


def test_wrong_package_version_is_a_code_mismatch(chronos, monkeypatch):
    fake_distribution(monkeypatch, "chronos-forecasting", "3.0.1")
    assert chronos.check_model()["status"] == "code_revision_mismatch"
    with pytest.raises(DomainError, match="model_code_revision_mismatch"):
        chronos.forecast(request())
    assert FakePipeline.loads == []


def test_missing_weights_are_not_downloaded_by_inference(chronos, tmp_path):
    for path in (tmp_path).rglob("model.safetensors"):
        path.unlink()
    assert chronos.check_model()["status"] == "weights_missing"
    with pytest.raises(DomainError, match="model_not_prepared"):
        chronos.forecast(request())
    assert FakePipeline.loads == []


def test_load_failure_is_structured(chronos, monkeypatch):
    def raise_on_load(cls, path, **kwargs):
        raise RuntimeError("fixture load failure")

    monkeypatch.setattr(FakePipeline, "from_pretrained", classmethod(raise_on_load))
    with pytest.raises(DomainError, match="model_load_failed"):
        chronos.forecast(request())


def test_inference_failure_is_structured(chronos, monkeypatch):
    def fail(self, *args, **kwargs):
        raise RuntimeError("fixture inference failure")

    monkeypatch.setattr(FakePipeline, "predict_quantiles", fail)
    with pytest.raises(DomainError, match="model_inference_failed"):
        chronos.forecast(request())


def test_bad_output_shape_is_rejected(chronos, monkeypatch):
    def wrong(self, inputs, prediction_length, quantile_levels, cross_learning):
        return [FakeTensor(np.zeros((1, prediction_length, 3)))], []

    monkeypatch.setattr(FakePipeline, "predict_quantiles", wrong)
    with pytest.raises(DomainError, match="invalid_model_output"):
        chronos.forecast(request())


def test_release_frees_the_model_and_reloads_on_next_use(chronos):
    chronos.forecast(request())
    chronos.release()
    assert chronos.check_model()["status"] == "cached"
    chronos.forecast(request())
    assert len(FakePipeline.loads) == 2


def test_weights_with_wrong_digest_fail_preparation_before_loading(chronos):
    # The fixture weights are not the pinned file, so preparation must refuse them.
    with pytest.raises(DomainError, match="model_weights_mismatch"):
        chronos.prepare_model()
    assert FakePipeline.loads == []


def test_provenance_cannot_be_relabelled(chronos):
    with pytest.raises(AttributeError):
        chronos.revision = "other"
