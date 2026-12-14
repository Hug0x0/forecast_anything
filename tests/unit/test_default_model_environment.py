"""FORECAST_ANYTHING_MODEL is checked like config.json at startup (review A7)."""

import json
import sys

import pytest

from forecast_anything import cli
from forecast_anything.contracts import DomainError
from forecast_anything.workspace_config import default_model_from_environment


def test_unset_means_the_legacy_timestral_default(monkeypatch):
    monkeypatch.delenv("FORECAST_ANYTHING_MODEL", raising=False)
    assert default_model_from_environment() == "timestral"


@pytest.mark.parametrize("value", ["timesfm_3", "bogus", ""])
def test_invalid_values_are_refused(monkeypatch, value):
    monkeypatch.setenv("FORECAST_ANYTHING_MODEL", value)
    with pytest.raises(DomainError, match="invalid_workspace_model"):
        default_model_from_environment()


def test_a_valid_catalog_default_is_accepted(monkeypatch):
    monkeypatch.setenv("FORECAST_ANYTHING_MODEL", "chronos_3_mini")
    assert default_model_from_environment() == "chronos_3_mini"


@pytest.mark.parametrize("value", ["timesfm_3", "bogus"])
def test_worker_startup_refuses_an_invalid_default(
    monkeypatch, tmp_path, capsys, value
):
    monkeypatch.setenv("FORECAST_ANYTHING_MODEL", value)
    argv = ["forecast-anything", "worker", "--once", "--db", str(tmp_path / "state.db")]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "argv", argv)
        assert cli.main() == 2
    assert json.loads(capsys.readouterr().err)["code"] == "invalid_workspace_model"
