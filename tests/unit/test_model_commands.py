"""Model choice for workspaces: defaults, switching, refusal and licence acceptance."""

import json
import os
import stat
from types import SimpleNamespace

import pytest

from forecast_anything import model_commands
from forecast_anything.contracts import DomainError
from forecast_anything.providers.models import NEW_WORKSPACE_MODEL
from forecast_anything.workspace_config import (
    create_workspace,
    load_workspace,
    workspace_model,
)


@pytest.fixture
def csv_root(tmp_path):
    root = tmp_path / "csv"
    root.mkdir()
    return root


@pytest.fixture(autouse=True)
def isolated_licenses(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "FORECAST_ANYTHING_MODEL_LICENSES", str(tmp_path / "licenses.json")
    )


def _ready(monkeypatch, status="cached"):
    """Pretend every catalog model is prepared; no package or weights are touched."""

    class Provider:
        def check_model(self):
            return {
                "status": status,
                "prepare_command": "forecast-anything model prepare",
            }

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider()
    )


def test_a_legacy_area_without_a_model_key_keeps_timestral(tmp_path, csv_root):
    path = create_workspace(tmp_path / "old", csv_root, 8123)
    assert workspace_model(load_workspace(path)) == "timestral"


def test_a_new_area_writes_its_model_explicitly(tmp_path, csv_root):
    path = create_workspace(tmp_path / "new", csv_root, 8124, model=NEW_WORKSPACE_MODEL)
    config = json.loads(path.read_text())
    assert config["model"] == "chronos_3_small"
    assert "timestral_model" not in config


def test_model_and_timestral_model_cannot_both_be_set(tmp_path, csv_root):
    with pytest.raises(ValueError):
        create_workspace(
            tmp_path / "both",
            csv_root,
            8125,
            model="chronos_3_small",
            timestral_model="123m",
        )


def test_timesfm_3_cannot_be_a_workspace_default(tmp_path, csv_root):
    with pytest.raises(ValueError):
        create_workspace(tmp_path / "tfm", csv_root, 8126, model="timesfm_3")


def test_a_hand_edited_config_with_timesfm_3_is_rejected(tmp_path, csv_root):
    path = create_workspace(
        tmp_path / "edited", csv_root, 8127, model=NEW_WORKSPACE_MODEL
    )
    config = json.loads(path.read_text())
    config["model"] = "timesfm_3"
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError):
        load_workspace(path)


def test_use_refuses_a_model_that_is_not_prepared(tmp_path, csv_root, monkeypatch):
    path = create_workspace(tmp_path / "use", csv_root, 8128, model=NEW_WORKSPACE_MODEL)
    _ready(monkeypatch, status="missing_dependency")
    before = path.read_text()
    with pytest.raises(DomainError, match="model_not_prepared"):
        model_commands.use("timestral", path)
    assert path.read_text() == before


def test_use_refuses_timesfm_3(tmp_path, csv_root):
    path = create_workspace(
        tmp_path / "tfm-use", csv_root, 8129, model=NEW_WORKSPACE_MODEL
    )
    with pytest.raises(DomainError, match="model_not_default"):
        model_commands.use("timesfm_3", path)


def test_use_switches_default_and_keeps_owner_only_permissions(
    tmp_path, csv_root, monkeypatch
):
    path = create_workspace(tmp_path / "switch", csv_root, 8130, timestral_model="123m")
    _ready(monkeypatch)
    result = model_commands.use("chronos_3_small", path)
    config = load_workspace(path)
    assert workspace_model(config) == "chronos_3_small"
    # The size behind the timestral ID survives a switch (review A2).
    assert config["timestral_model"] == "123m"
    assert result["previous"] == "timestral"
    assert result["restart_required"] is True
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_setup_refuses_to_switch_an_existing_area_silently(tmp_path, csv_root):
    path = create_workspace(
        tmp_path / "exists", csv_root, 8131, model=NEW_WORKSPACE_MODEL
    )
    config = load_workspace(path)
    with pytest.raises(DomainError) as error:
        model_commands.check_setup_model(config, path, "timestral", None)
    assert error.value.code == "workspace_model_conflict"
    assert "model use timestral" in error.value.details["recovery"]


def test_setup_keeps_an_existing_area_when_the_model_matches(tmp_path, csv_root):
    path = create_workspace(
        tmp_path / "same", csv_root, 8132, model=NEW_WORKSPACE_MODEL
    )
    model_commands.check_setup_model(
        load_workspace(path), path, NEW_WORKSPACE_MODEL, None
    )


def test_new_area_defaults_to_chronos_unless_timestral_was_chosen():
    assert model_commands.new_workspace_model(None, None) == "chronos_3_small"
    assert model_commands.new_workspace_model(None, "123m") is None
    assert (
        model_commands.new_workspace_model("chronos_3_mini", None) == "chronos_3_mini"
    )


def test_wrong_licence_id_is_refused_before_anything_runs(monkeypatch):
    class Provider:
        def check_model(self):
            return {"status": "cached", "prepare_command": "prepare"}

        def prepare_model(self):
            raise AssertionError("preparation must not run")

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider()
    )
    with pytest.raises(DomainError, match="license_id_mismatch"):
        model_commands.prepare("timesfm_3", None, None, accept_license="wrong-licence")


def test_accepting_the_timesfm_licence_is_recorded_before_preparing(
    monkeypatch, tmp_path
):
    from forecast_anything.model_licenses import is_accepted
    from forecast_anything.providers.models import model_spec

    seen = []

    class Provider:
        def check_model(self):
            return {"status": "cached", "prepare_command": "prepare"}

        def prepare_model(self):
            seen.append(
                is_accepted(
                    "timesfm-non-commercial-license-v1.0",
                    model_spec("timesfm_3").revision,
                )
            )
            return {"status": "loaded"}

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider()
    )
    result = model_commands.prepare(
        "timesfm_3", None, None, accept_license="timesfm-non-commercial-license-v1.0"
    )
    assert result["status"] == "loaded"
    assert seen == [True]


def test_status_output_is_json_by_default(monkeypatch, capsys):
    monkeypatch.setattr(
        model_commands, "status", lambda *a, **k: {"status": "cached", "ready": False}
    )
    args = SimpleNamespace(
        model_action="status",
        model=None,
        config=None,
        timestral_model=None,
        json=False,
        accept_license=None,
    )
    assert model_commands.run_command(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "cached"


def test_preparing_one_model_reports_others_that_stopped_being_ready(monkeypatch):
    # review B3: an install can break a model that was ready before it (§5.2).
    from forecast_anything.providers.models import MODELS

    state = dict.fromkeys(MODELS, "missing_dependency")
    state["chronos_3_small"] = "cached"
    state["timesfm_2_5"] = "missing_dependency"

    class Provider:
        def __init__(self, model_id):
            self.model_id = model_id

        def check_model(self):
            return {"status": state[self.model_id], "prepare_command": "prepare"}

        def prepare_model(self):
            state["timesfm_2_5"] = "loaded"
            state["chronos_3_small"] = "missing_dependency"  # the install broke it
            return {"status": state[self.model_id], "prepare_command": "prepare"}

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider(model_id)
    )
    result = model_commands.prepare("timesfm_2_5", None, None)
    assert result["others_no_longer_ready"] == ["chronos_3_small"]


def test_setup_after_an_upgrade_names_the_other_cached_models(monkeypatch):
    # review B5: weights stay cached across an upgrade; the other models must be named.
    from forecast_anything.providers.models import MODELS

    state = dict.fromkeys(MODELS, "missing_dependency")
    state["timesfm_2_5"] = "cached"
    state["chronos_3_mini"] = "loaded"
    state["chronos_3_small"] = "cached"

    class Provider:
        def __init__(self, model_id):
            self.model_id = model_id

        def check_model(self):
            return {
                "status": state[self.model_id],
                "prepare_command": f"forecast-anything model prepare {self.model_id}",
            }

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider(model_id)
    )
    others = model_commands.other_cached_models("chronos_3_small")
    assert [row["id"] for row in others] == ["chronos_3_mini", "timesfm_2_5"]
    assert all(
        row["prepare_command"].startswith("forecast-anything model prepare")
        for row in others
    )


def test_weights_present_but_code_missing_is_still_listed_after_an_upgrade(monkeypatch):
    # review-2 A1: after an upgrade the code is gone but the weights stay cached.

    class Provider:
        def __init__(self, model_id):
            self.model_id = model_id

        def check_model(self):
            status = "missing_dependency"
            return {
                "status": status,
                "cached": False,
                "prepare_command": f"prepare {self.model_id}",
            }

        def weights_present(self):
            return self.model_id == "chronos_3_mini"

    monkeypatch.setattr(
        model_commands, "provider_for", lambda model_id, config=None: Provider(model_id)
    )
    rows = model_commands.other_cached_models("chronos_3_small")
    assert [row["id"] for row in rows] == ["chronos_3_mini"]
    assert rows[0]["prepare_command"] == "prepare chronos_3_mini"


def test_a_123m_area_names_the_timestral_id_as_123m(tmp_path, monkeypatch):
    # review-2 A3: the label comes from the provider actually in use, not the 28M catalog entry.
    from forecast_anything.workspace_config import create_workspace

    monkeypatch.setenv(
        "FORECAST_ANYTHING_MODEL_LICENSES", str(tmp_path / "licenses.json")
    )
    csv = tmp_path / "csv"
    csv.mkdir()
    path = create_workspace(tmp_path / "area123", csv, 8160, timestral_model="123m")
    rows = {row["id"]: row for row in model_commands.list_models(path)["models"]}
    assert rows["timestral"]["label"] == "Timestral 123M"
    assert rows["timestral_123m"]["label"] == "Timestral 123M"
    assert rows["chronos_3_small"]["label"] == "Chronos-3 Small"
