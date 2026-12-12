"""``forecast-anything mcp`` without ``--config`` uses the workspace setup creates."""

import json
import os
import sys

import pytest

from forecast_anything import cli, setup_local
from forecast_anything.workspace_config import create_workspace

pytest.importorskip("mcp")


@pytest.fixture
def run_mcp(monkeypatch, tmp_path):
    """Run the command against a temporary default workspace, without serving."""
    for name in [name for name in os.environ if name.startswith("FORECAST_ANYTHING_")]:
        monkeypatch.delenv(name)
    # apply_workspace writes os.environ directly; this restores it afterwards.
    monkeypatch.setattr(os, "environ", os.environ.copy())
    workspace = tmp_path / "workspace"
    monkeypatch.setattr(setup_local, "default_workspace", lambda: workspace)
    served = []
    monkeypatch.setattr(
        "forecast_anything.mcp_adapter.server.run_stdio",
        lambda: (
            served.append(
                {
                    name: os.environ.get(name)
                    for name in (
                        "FORECAST_ANYTHING_WORKSPACE_TOKEN",
                        "FORECAST_ANYTHING_MCP_API_URL",
                    )
                }
            )
            or 0
        ),
    )

    def run(*args, **env):
        for name, value in env.items():
            os.environ[name] = value
        monkeypatch.setattr(sys, "argv", ["forecast-anything", "mcp", *args])
        return cli.main(), served

    return run, workspace


def test_the_default_workspace_configures_the_adapter(run_mcp, tmp_path):
    run, workspace = run_mcp
    sources = tmp_path / "sources"
    sources.mkdir()
    config = json.loads(create_workspace(workspace, sources, 8123).read_text())

    code, served = run()

    assert code == 0
    assert served == [
        {
            "FORECAST_ANYTHING_WORKSPACE_TOKEN": config["token"],
            "FORECAST_ANYTHING_MCP_API_URL": "http://127.0.0.1:8123",
        }
    ]


def test_a_missing_workspace_names_the_setup_command(run_mcp, capsys):
    run, _ = run_mcp

    code, served = run()
    output = capsys.readouterr()

    assert code == 2
    assert served == []
    assert output.out == ""
    error = json.loads(output.err)
    assert error["code"] == "workspace_not_set_up"
    assert "setup --client none --prepare-model" in error["details"]["recovery"]


def test_an_environment_configuration_wins_over_the_default_workspace(run_mcp):
    run, _ = run_mcp

    code, served = run(FORECAST_ANYTHING_WORKSPACE_TOKEN="operator-token")

    assert code == 0
    assert served[0]["FORECAST_ANYTHING_WORKSPACE_TOKEN"] == "operator-token"


def test_a_damaged_workspace_is_reported_without_serving(run_mcp, capsys):
    run, workspace = run_mcp
    workspace.mkdir()
    (workspace / "config.json").write_text("{}", encoding="utf-8")

    code, served = run()

    assert code == 2
    assert served == []
    assert capsys.readouterr().out == ""
