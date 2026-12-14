"""Every read tool must reach a route the MCP client accepts (review-3 A1)."""

from forecast_anything.mcp_adapter import client as core_client
from forecast_anything.mcp_adapter.catalog import CATALOG
from forecast_anything.mcp_adapter.forecast_tools import _READS


def test_every_read_tool_path_is_an_accepted_get_route():
    for name, (resource, identifier) in _READS.items():
        path = f"/v1/{resource}"
        if identifier:
            path += "/example-id"
        if name == "list_run_evaluations":
            path += "/evaluations"
        if name == "list_backtest_origins":
            path += "/origins"
        assert core_client._ROUTES["GET"].fullmatch(path), (name, path)


def test_the_comparison_read_tool_is_a_known_read_tool():
    assert "get_model_comparison" in _READS
    assert "get_model_comparison" in CATALOG
