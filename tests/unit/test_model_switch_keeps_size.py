"""model use must keep the Timestral size of an area (review A2)."""

import json

import pytest

from forecast_anything import model_commands
from forecast_anything.workspace_config import (
    create_workspace,
    load_workspace,
    workspace_model,
)


@pytest.fixture(autouse=True)
def licences(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "FORECAST_ANYTHING_MODEL_LICENSES", str(tmp_path / "licenses.json")
    )


@pytest.fixture
def ready(monkeypatch):
    class Provider:
        def check_model(self):
            return {"status": "cached", "prepare_command": "prepare"}

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider()
    )


def _area(tmp_path):
    csv = tmp_path / "csv"
    csv.mkdir()
    return create_workspace(tmp_path / "area", csv, 8140, timestral_model="123m")


def test_switching_away_and_back_keeps_the_timestral_123m_size(tmp_path, ready):
    path = _area(tmp_path)
    model_commands.use("chronos_3_small", path)
    config = load_workspace(path)
    assert config["timestral_model"] == "123m"
    assert model_commands.provider_size("timestral", config) == "123m"

    model_commands.use("timestral", path)
    config = load_workspace(path)
    assert workspace_model(config) == "timestral"
    assert model_commands.provider_size("timestral", config) == "123m"


def test_a_config_with_both_keys_loads(tmp_path, ready):
    path = _area(tmp_path)
    config = json.loads(path.read_text())
    config["model"] = "timestral"
    path.write_text(json.dumps(config))
    assert load_workspace(path)["timestral_model"] == "123m"


def test_the_ledger_checkpoint_of_the_area_is_unchanged_after_switching(
    tmp_path, ready
):
    path = _area(tmp_path)
    before = load_workspace(path)["timestral_model"]
    model_commands.use("chronos_3_small", path)
    assert load_workspace(path)["timestral_model"] == before
