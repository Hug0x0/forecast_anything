"""server.json, the README ownership line and the command the MCP Registry describes."""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVER = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]


def test_server_json_follows_the_package_version():
    [package] = SERVER["packages"]

    assert SERVER["version"] == package["version"] == PROJECT["version"]
    assert package["identifier"] == PROJECT["name"]


def test_the_readme_proves_ownership_of_the_registry_name():
    """The registry reads this line from the README of the PyPI release."""
    readme = (ROOT / PROJECT["readme"]).read_text(encoding="utf-8")

    assert f"<!-- mcp-name: {SERVER['name']} -->" in readme.splitlines()


def test_the_description_fits_the_registry_limit():
    assert 1 <= len(SERVER["description"]) <= 100


def test_the_registry_command_adds_the_mcp_extra_and_serves_stdio():
    """Clients run ``uvx <runtimeArguments> forecast-anything==<version> mcp``."""
    [package] = SERVER["packages"]
    python, *extras = package["runtimeArguments"]
    added = [argument["value"] for argument in extras]

    assert package["runtimeHint"] == "uvx"
    # Without it, uvx can pick an older system Python and refuse to resolve.
    assert (python["name"], python["value"]) == ("--python", "3.12")
    assert {argument["name"] for argument in extras} == {"--with"}
    assert added == PROJECT["optional-dependencies"]["mcp"]
    assert [argument["value"] for argument in package["packageArguments"]] == ["mcp"]
    assert package["transport"] == {"type": "stdio"}
