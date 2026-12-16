"""A workspace whose default is Chronos must not depend on Timestral (review A1)."""

import sys
from types import SimpleNamespace

import pytest

from forecast_anything import cli
from forecast_anything.contracts import DomainError


class ReadyModel:
    """Stands in for a prepared catalog model; records verification calls."""

    def __init__(self):
        self.verified = 0

    def capabilities(self):
        raise AssertionError("not needed here")

    def verify_cached_model(self):
        self.verified += 1

    def check_model(self):
        return {"status": "loaded", "cached": True, "ready": True}


class ExplodingTimestral:
    def verify_cached_model(self):
        raise AssertionError("timestral must not be touched for a chronos workspace")

    def check_model(self):
        raise AssertionError("timestral must not be touched for a chronos workspace")


@pytest.fixture
def chronos_only(monkeypatch, tmp_path):
    chronos = ReadyModel()
    providers = {"chronos_3_small": chronos, "timestral": ExplodingTimestral()}
    monkeypatch.setattr(cli, "configured_providers", lambda *a, **k: providers)
    monkeypatch.setenv("FORECAST_ANYTHING_MODEL", "chronos_3_small")
    return chronos


def test_verify_default_model_uses_the_workspace_default(chronos_only):
    runtime = SimpleNamespace(
        required_provider="chronos_3_small",
        providers={"chronos_3_small": chronos_only, "timestral": ExplodingTimestral()},
    )
    cli.verify_default_model(runtime)
    assert chronos_only.verified == 1


def test_verify_default_model_reports_a_missing_default_clearly(chronos_only):
    runtime = SimpleNamespace(required_provider=None, providers={})
    with pytest.raises(DomainError):
        cli.verify_default_model(runtime)


def test_worker_once_with_verify_model_loads_the_chronos_default(
    chronos_only, tmp_path, capsys
):
    db = tmp_path / "state.db"
    argv = ["forecast-anything", "worker", "--once", "--verify-model", "--db", str(db)]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "argv", argv)
        assert cli.main() == 0
    assert chronos_only.verified == 1
    assert '"job_ids"' in capsys.readouterr().out
