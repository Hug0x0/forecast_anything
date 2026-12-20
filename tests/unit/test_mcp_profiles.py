"""Essential and full MCP tool profiles."""

import asyncio
import json
import re
from pathlib import Path

import pytest
from mcp_tool_fixtures import NAMES, connected, payload

from forecast_anything.cli_arguments import build_parser
from forecast_anything.mcp_adapter.agent_descriptions import DESCRIPTIONS
from forecast_anything.mcp_adapter.catalog import (
    APP_ONLY,
    CATALOG,
    ESSENTIAL,
    PROFILES,
)
from forecast_anything.mcp_adapter.config import McpConfig, McpConfigError


def test_profiles_are_consistent():
    # App-only tools ride along in both profiles so the view can call them.
    assert {tool.name for tool in PROFILES["essential"]} == set(ESSENTIAL) | APP_ONLY
    assert len(ESSENTIAL) == len(set(ESSENTIAL))
    assert {tool.name for tool in PROFILES["full"]} == NAMES
    assert set(DESCRIPTIONS) == set(ESSENTIAL)
    assert {"save_receipt_image"} == APP_ONLY
    assert not (APP_ONLY & set(ESSENTIAL))


def test_essential_descriptions_only_point_to_essential_tools():
    tool_names = set(CATALOG)
    for name in ESSENTIAL:
        mentioned = set(re.findall(r"[a-z]+(?:_[a-z]+)+", CATALOG[name].description))
        assert mentioned & tool_names <= set(ESSENTIAL), name


def test_essential_profile_is_much_lighter_than_full():
    def size(tools):
        return sum(
            len(json.dumps(tool.schema().model_dump(mode="json", exclude_none=True)))
            for tool in tools
        )

    # open_context_view carries the three presentation schemas in its output, so
    # the essential profile is about a third of the full catalog, not a quarter.
    # The model-comparison pair adds weight on purpose: get_model_comparison is what
    # lets the assistant read a comparison result, so the bound is 2.75, not 3.
    assert size(PROFILES["essential"]) * 2.75 < size(PROFILES["full"])


def test_profile_configuration(monkeypatch):
    monkeypatch.setenv("FORECAST_ANYTHING_WORKSPACE_TOKEN", "token")
    monkeypatch.delenv("FORECAST_ANYTHING_MCP_PROFILE", raising=False)
    assert McpConfig.from_env().profile == "essential"
    monkeypatch.setenv("FORECAST_ANYTHING_MCP_PROFILE", "full")
    assert McpConfig.from_env().profile == "full"
    monkeypatch.setenv("FORECAST_ANYTHING_MCP_PROFILE", "everything")
    with pytest.raises(McpConfigError):
        McpConfig.from_env()
    assert McpConfig(workspace_token="token").profile == "full"


def test_mcp_profile_flag():
    parser = build_parser(("28m",))
    assert parser.parse_args(["mcp"]).profile is None
    assert parser.parse_args(["mcp", "--profile", "full"]).profile == "full"


def test_essential_server_lists_and_accepts_only_its_tools(monkeypatch):
    config = McpConfig(workspace_token="private-token", profile="essential")

    async def check():
        async with connected(
            monkeypatch,
            lambda request: pytest.fail("a refused tool made an HTTP request"),
            config=config,
        ) as client:
            listed = {tool.name for tool in (await client.list_tools()).tools}
            refused = await client.call_tool("get_snapshot", {"snapshot_id": "s"})
            unknown = await client.call_tool("not_a_tool", {})
        # The app-only tool is listed with its visibility; hosts keep it from the model.
        assert listed == set(ESSENTIAL) | APP_ONLY
        assert payload(refused) == {"ok": False, "code": "tool_not_in_profile"}
        assert payload(unknown) == {"ok": False, "code": "unknown_tool"}

    asyncio.run(check())


def test_readme_states_the_essential_tool_count():
    # The README is what people read before connecting; it must not drift from the catalog.
    readme = (Path(__file__).parents[2] / "README.md").read_text(encoding="utf-8")
    stated = re.search(r"essential\*\* profile has (\d+) tools", readme)
    assert stated is not None
    visible = sum(tool.model_visible for tool in PROFILES["essential"])
    assert int(stated.group(1)) == visible


def test_writes_are_not_marked_destructive():
    for tool in PROFILES["full"]:
        assert tool.schema().annotations.destructive_hint is False
