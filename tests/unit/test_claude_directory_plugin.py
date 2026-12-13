"""The plugin for Anthropic's directory holds instructions and nothing that runs.

The directory accepts local MCP servers, hooks and scripts only from Verified
organizations. This folder is the version for it; the plugin with the server
stays in packaging/claude-code-plugin.
"""

import json
import re
import tomllib
from pathlib import Path

from forecast_anything.cli_arguments import build_parser
from forecast_anything.connectors.public import _HOSTS as PUBLIC_HOSTS
from forecast_anything.providers.configuration import TIMESTRAL_MODELS

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "packaging" / "claude-directory-plugin" / "forecast-anything"
FULL_PLUGIN = ROOT / "packaging" / "claude-code-plugin" / "forecast-anything"
SETUP_SKILL = PLUGIN / "skills" / "setup" / "SKILL.md"
SHARED_SKILL = Path("skills", "forecast-anything", "SKILL.md")
INSTALL = 'uv tool install "forecast-anything[mcp]"'
SETUP = "~/.local/bin/forecast-anything setup --client claude-code --prepare-model"


def _manifest() -> dict:
    path = PLUGIN / ".claude-plugin" / "plugin.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_plugin_holds_only_its_manifest_icon_readme_and_skills():
    files = {p.relative_to(PLUGIN).as_posix() for p in PLUGIN.rglob("*") if p.is_file()}

    assert files == {
        ".claude-plugin/icon.png",
        ".claude-plugin/plugin.json",
        "README.md",
        "skills/forecast-anything/SKILL.md",
        "skills/setup/SKILL.md",
    }
    assert not {"mcpServers", "hooks", "commands", "agents"} & set(_manifest())


def test_the_manifest_matches_the_package_version_and_the_icon():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    manifest = _manifest()

    assert manifest["name"] == "forecast-anything"
    assert manifest["version"] == pyproject["project"]["version"]
    assert (PLUGIN / manifest["icon"]).is_file()


def test_the_listing_links_point_to_pages_in_this_repository():
    manifest = _manifest()
    pages = f"{manifest['repository']}/blob/main/"

    assert manifest["supportUrl"] == f"{manifest['repository']}/issues"
    for key in ("homepage", "documentationUrl", "privacyPolicyUrl"):
        assert manifest[key].startswith(pages)
        assert (ROOT / manifest[key].removeprefix(pages)).is_file()


def test_the_privacy_page_names_every_host_the_program_contacts():
    text = (ROOT / "docs" / "privacy.md").read_text(encoding="utf-8")

    for host in PUBLIC_HOSTS:
        assert f"`{host}`" in text


def test_both_plugins_teach_the_same_forecasting_steps():
    assert (PLUGIN / SHARED_SKILL).read_bytes() == (
        FULL_PLUGIN / SHARED_SKILL
    ).read_bytes()


def test_the_user_runs_the_install_commands_after_the_explanation():
    text = SETUP_SKILL.read_text(encoding="utf-8")
    explained = text.index("ask whether they want to go on")

    assert "The user runs every command that installs" in text
    assert "Do not run those commands for them" in text
    for command in (INSTALL, SETUP):
        assert text.index(command) > explained
    for disclosed in ("Modified MIT", "background service", "MCP server"):
        assert text.index(disclosed) < text.index(INSTALL)
    # "!`command`" runs when a skill loads, and allowed-tools skips the prompt.
    for skill in PLUGIN.glob("skills/*/SKILL.md"):
        content = skill.read_text(encoding="utf-8")
        assert "!`" not in content
        assert "allowed-tools" not in content


def test_the_documented_setup_command_parses():
    options = build_parser(TIMESTRAL_MODELS).parse_args(SETUP.split()[1:])

    assert options.client == "claude-code" and options.prepare_model


def test_the_readme_discloses_what_the_commands_install():
    text = (PLUGIN / "README.md").read_text(encoding="utf-8")
    prose = re.sub(r"```.*?```", "", text, flags=re.DOTALL)

    assert len(prose.split()) >= 40
    assert INSTALL in text and SETUP in text
    for disclosed in (
        "background service that starts at login",
        "local MCP server",
        "Modified MIT license",
        "pinned revisions",
    ):
        assert disclosed in prose
