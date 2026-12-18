"""TimesFM 2.5 adapter with a fake package: compile horizons, quantile mapping, provenance."""

import sys
from types import SimpleNamespace
from typing import ClassVar

import numpy as np
import pytest
from model_adapter_fixtures import (
    fake_distribution,
    install_snapshot,
    request,
)

from forecast_anything.contracts import DomainError
from forecast_anything.providers.models import model_spec
from forecast_anything.providers.timesfm import TimesFM25Provider


class FakeTimesFM25:
    loads: ClassVar[list] = []
    compiled: ClassVar[list] = []
    forecast_calls: ClassVar[list] = []

    @classmethod
    def from_pretrained(cls, path, *, torch_compile):
        assert torch_compile is False
        cls.loads.append(path)
        return cls()

    def compile(self, config):
        self.compiled.append(config)

    def forecast(self, horizon, inputs):
        assert len(inputs) == 1, "each series is forecast on its own"
        self.forecast_calls.append((horizon, np.array(inputs[0])))
        max_h = self.compiled[-1].max_horizon
        quantiles = np.zeros((1, max_h, 10), dtype=np.float32)
        quantiles[..., :] = np.arange(10, dtype=np.float32)  # decile j has value j
        return np.zeros((1, max_h)), quantiles


@pytest.fixture(autouse=True)
def reset_fakes():
    FakeTimesFM25.loads, FakeTimesFM25.compiled, FakeTimesFM25.forecast_calls = (
        [],
        [],
        [],
    )


@pytest.fixture
def timesfm_25(monkeypatch, tmp_path):
    spec = model_spec("timesfm_2_5")
    install_snapshot(monkeypatch, tmp_path, spec.checkpoint, spec.revision)
    fake_distribution(monkeypatch, "timesfm", "3.0.2")
    monkeypatch.setitem(
        sys.modules,
        "timesfm",
        SimpleNamespace(
            TimesFM_2p5_200M_torch=FakeTimesFM25,
            ForecastConfig=lambda **kwargs: SimpleNamespace(**kwargs),
        ),
    )
    return TimesFM25Provider(spec)


def test_short_horizon_compiles_for_128_steps(timesfm_25):
    timesfm_25.forecast(request(horizon=9))
    assert [c.max_horizon for c in FakeTimesFM25.compiled] == [128]


def test_long_horizon_recompiles_once_for_1024_steps(timesfm_25):
    timesfm_25.forecast(request(horizon=9))
    timesfm_25.forecast(request(horizon=200))
    timesfm_25.forecast(request(horizon=201))
    assert [c.max_horizon for c in FakeTimesFM25.compiled] == [128, 1024]


def test_horizon_above_1024_is_rejected_before_compiling(timesfm_25):
    with pytest.raises(DomainError, match="unsupported_horizon"):
        timesfm_25.forecast(request(horizon=1025))
    assert FakeTimesFM25.compiled == []


def test_quantile_columns_map_to_deciles_and_point_is_median(timesfm_25):
    result = timesfm_25.forecast(request(horizon=3))

    assert result.quantiles["0.1"][0][0] == 1.0
    assert result.quantiles["0.5"][0][0] == 5.0
    assert result.quantiles["0.9"][0][0] == 9.0
    assert result.point == result.quantiles["0.5"]
    assert len(result.quantiles) == 9


def test_series_are_forecast_one_at_a_time_with_gaps_kept(timesfm_25):
    timesfm_25.forecast(request(horizon=2))
    assert len(FakeTimesFM25.forecast_calls) == 2
    assert any(np.isnan(call[1]).any() for call in FakeTimesFM25.forecast_calls)


def test_release_recompiles_for_the_next_forecast(timesfm_25):
    timesfm_25.forecast(request(horizon=2))
    timesfm_25.release()
    timesfm_25.forecast(request(horizon=2))
    assert len(FakeTimesFM25.loads) == 2
    assert [c.max_horizon for c in FakeTimesFM25.compiled] == [128, 128]


def test_timesfm_25_requires_the_torch_extra_of_its_pinned_package(timesfm_25):
    assert timesfm_25._install_requirement() == "timesfm[torch]==3.0.2"


def test_timesfm_25_assumptions_name_gap_and_floor_rules(timesfm_25):
    result = timesfm_25.forecast(request(horizon=2))
    text = " ".join(result.assumptions)
    assert "gaps are interpolated" in text
    assert "floored at zero" in text


def test_timesfm_25_refuses_known_future(timesfm_25):
    r = request()
    r.known_future = r.snapshot
    with pytest.raises(DomainError, match="unsupported_known_future"):
        timesfm_25.forecast(r)


def test_timesfm_25_missing_package_blocks_before_loading(timesfm_25, monkeypatch):
    fake_distribution(monkeypatch, "timesfm", None)
    with pytest.raises(DomainError, match="missing_model_dependency"):
        timesfm_25.forecast(request(horizon=2))
    assert FakeTimesFM25.loads == []


def test_timesfm_25_provider_revision_names_its_inference_settings(timesfm_25):
    revision = timesfm_25.capabilities().provider_revision
    assert "timesfm==3.0.2" in revision
    assert "inference=context=1024" in revision
