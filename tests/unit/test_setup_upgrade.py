"""Setup after an upgrade: restart a service on old code, name the model fix."""

import pytest

from forecast_anything import setup_local
from forecast_anything.contracts import DomainError


class Provider:
    def __init__(self, error=None):
        self.error = error

    def verify_cached_model(self):
        if self.error:
            raise DomainError(self.error, {"expected": "abc"})


class Agent:
    def __init__(self, versions):
        self.versions = list(versions)
        self.actions = []

    def run(self, action):
        self.actions.append(action)

    def inspect(self):
        service = self.versions.pop(0) if len(self.versions) > 1 else self.versions[0]
        return {
            "ready": service == "0.3.2",
            "authentication": "accepted",
            "runtime_version": service,
            "client_version": "0.3.2",
            "recovery": [],
        }


def run_setup(tmp_path, monkeypatch, agent, provider):
    monkeypatch.setattr(setup_local.sys, "platform", "darwin")
    monkeypatch.setattr(setup_local, "find_spec", lambda name: object())
    monkeypatch.setattr(
        setup_local, "configured_providers", lambda model: {"timestral": provider}
    )
    monkeypatch.setattr(setup_local, "user_service", lambda cfg, exe: agent)
    monkeypatch.setattr(setup_local, "_client_lock", lambda c: tmp_path / "c.lock")
    return setup_local.setup(
        tmp_path / "ws",
        None,
        None,
        None,
        None,
        False,
        tmp_path / "bin",
        # Timestral is chosen explicitly: a new area now defaults to Chronos-3 Small.
        timestral_model="28m",
        client="none",
    )


def test_a_service_still_on_the_previous_version_is_restarted_once(
    tmp_path, monkeypatch
):
    agent = Agent(["0.3.1", "0.3.2"])
    report = run_setup(tmp_path, monkeypatch, agent, Provider())
    assert agent.actions == ["install", "start", "restart"]
    assert report["ready"] is True


def test_a_current_service_is_not_restarted(tmp_path, monkeypatch):
    agent = Agent(["0.3.2"])
    run_setup(tmp_path, monkeypatch, agent, Provider())
    assert agent.actions == ["install", "start"]


def test_missing_model_code_after_an_upgrade_names_prepare_model(tmp_path, monkeypatch):
    agent = Agent(["0.3.2"])
    with pytest.raises(DomainError) as error:
        run_setup(tmp_path, monkeypatch, agent, Provider("missing_model_dependency"))
    assert error.value.code == "missing_model_dependency"
    assert "--prepare-model" in error.value.details["recovery"]
    assert agent.actions == []
