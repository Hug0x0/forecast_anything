"""The demo picks its model without downloading; the receipt names the model it used (B1)."""

import pytest

from forecast_anything import demo
from forecast_anything.contracts import DomainError
from forecast_anything.demo import DemoError


class Model:
    def __init__(self, model_id, status):
        self.model_id = model_id
        self.status = status

    def check_model(self):
        return {
            "status": self.status,
            "label": {
                "chronos_3_small": "Chronos-3 Small",
                "timestral": "Timestral 28M",
            }[self.model_id],
            "prepare_command": f"forecast-anything model prepare {self.model_id}",
        }

    def verify_cached_model(self):
        pass


def _fleet(monkeypatch, chronos, timestral):
    providers = {
        "chronos_3_small": Model("chronos_3_small", chronos),
        "timestral": Model("timestral", timestral),
    }
    monkeypatch.setattr(demo, "_provider", lambda model_id: providers[model_id])


def test_the_default_demo_model_is_chronos_when_it_is_ready(monkeypatch):
    _fleet(monkeypatch, "cached", "cached")
    model_id, _provider = demo.choose_model(None)
    assert model_id == "chronos_3_small"


def test_timestral_is_the_fallback_when_chronos_is_not_ready(monkeypatch):
    _fleet(monkeypatch, "missing_dependency", "cached")
    model_id, _ = demo.choose_model(None)
    assert model_id == "timestral"


def test_no_ready_model_explains_how_to_prepare_chronos(monkeypatch):
    _fleet(monkeypatch, "weights_missing", "weights_missing")
    with pytest.raises(
        DemoError, match="forecast-anything model prepare chronos_3_small"
    ):
        demo.choose_model(None)


def test_an_explicit_model_is_used_only_if_ready(monkeypatch):
    _fleet(monkeypatch, "missing_dependency", "cached")
    with pytest.raises(DemoError, match="model prepare chronos_3_small"):
        demo.choose_model("chronos_3_small")


def test_a_model_outside_the_catalog_is_never_a_demo_model(monkeypatch):
    _fleet(monkeypatch, "cached", "cached")
    with pytest.raises(DomainError, match="unknown_model"):
        demo.choose_model("timesfm_3")
