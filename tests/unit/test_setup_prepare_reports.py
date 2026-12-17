"""setup reports what a model install did to the others (review-2 A1, A2)."""

from forecast_anything import model_commands, setup_local
from forecast_anything.providers.models import MODELS


class Agent:
    def run(self, action):
        pass

    def inspect(self):
        return {
            "ready": True,
            "authentication": "accepted",
            "runtime_version": "0.3.2",
            "client_version": "0.3.2",
            "recovery": [],
        }


def _fleet(monkeypatch, tmp_path, state, *, weights):
    """Fake providers whose status lives in `state`; preparing timestral breaks chronos."""

    class Provider:
        def __init__(self, model_id):
            self.model_id = model_id

        def check_model(self):
            return {
                "status": state[self.model_id],
                "cached": state[self.model_id] in {"cached", "loaded"},
                "prepare_command": f"prepare {self.model_id}",
            }

        def weights_present(self):
            # A cached or loaded status means the weights are there.
            return self.model_id in weights or state[self.model_id] in {
                "cached",
                "loaded",
            }

        def verify_cached_model(self):
            pass

        def prepare_model(self):
            state["timestral"] = "loaded"
            state["chronos_3_small"] = "missing_dependency"  # the install broke chronos
            return {
                "status": state["timestral"],
                "prepare_command": "prepare timestral",
            }

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider(model_id)
    )
    monkeypatch.setattr(
        setup_local,
        "configured_providers",
        lambda model: {"timestral": Provider("timestral")},
    )
    monkeypatch.setattr(setup_local.sys, "platform", "darwin")
    monkeypatch.setattr(setup_local, "find_spec", lambda name: object())
    monkeypatch.setattr(setup_local, "user_service", lambda cfg, exe: Agent())
    monkeypatch.setattr(setup_local, "_client_lock", lambda c: tmp_path / "c.lock")
    monkeypatch.setattr(setup_local, "register_client", lambda *a, **k: "none")


def _state():
    state = dict.fromkeys(MODELS, "missing_dependency")
    state["chronos_3_small"] = "cached"
    state["timestral"] = "cached"
    return state


def test_prepare_reports_models_the_install_made_unusable(tmp_path, monkeypatch):
    state = _state()
    _fleet(monkeypatch, tmp_path, state, weights=set())
    report = setup_local.setup(
        tmp_path / "ws",
        None,
        None,
        None,
        None,
        True,
        tmp_path / "bin",
        timestral_model="28m",
        client="none",
    )
    assert report["others_no_longer_ready"] == ["chronos_3_small"]


def test_a_successful_setup_lists_the_other_cached_models(tmp_path, monkeypatch):
    state = _state()
    _fleet(monkeypatch, tmp_path, state, weights={"chronos_3_mini"})
    report = setup_local.setup(
        tmp_path / "ws",
        None,
        None,
        None,
        None,
        False,
        tmp_path / "bin",
        timestral_model="28m",
        client="none",
    )
    assert [row["id"] for row in report["other_cached_models"]] == [
        "chronos_3_mini",
        "chronos_3_small",
    ]
