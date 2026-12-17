"""An assistant reads a comparison through the real MCP client and the real API (review-3 A1)."""

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from test_backtest_api import T, setup
from test_model_comparison_api import _register_models

from forecast_anything.jobs import JobQueue
from forecast_anything.mcp_adapter.client import CoreClient
from forecast_anything.mcp_adapter.config import McpConfig
from forecast_anything.worker import Worker


def _forward_to(api_client):
    """Send each MCP HTTP request to the real API under test: same method, path and body."""

    def handler(request: httpx.Request) -> httpx.Response:
        headers = {
            k: v
            for k, v in request.headers.items()
            if k.lower() not in {"host", "content-length"}
        }
        response = api_client.request(
            request.method, request.url.path, content=request.content, headers=headers
        )
        return httpx.Response(
            response.status_code, headers=response.headers, content=response.content
        )

    return handler


@asynccontextmanager
async def _mcp_client(monkeypatch, handler, config):
    mcp = pytest.importorskip("mcp")
    from forecast_anything.mcp_adapter import server as server_module

    monkeypatch.setattr(server_module, "service_versions", lambda cfg: ("1", "1"))
    monkeypatch.setattr(
        server_module,
        "CoreClient",
        lambda cfg: CoreClient(cfg, transport=httpx.MockTransport(handler)),
    )
    async with mcp.Client(server_module.create_server(config)) as client:
        yield client


def _payload(result):
    value = result.structured_content
    assert value is not None and result.is_error is (not value["ok"]), result
    assert json.loads(result.content[0].text) == value
    return value


def test_submit_then_read_the_comparison_through_mcp(tmp_path, monkeypatch):
    ledger, runtime, _, _, api = setup(tmp_path)
    _register_models(runtime)
    config = McpConfig(workspace_token="test-token", source_ids=frozenset({"sales"}))

    async def run():
        async with _mcp_client(monkeypatch, _forward_to(api), config) as client:
            submitted = _payload(
                await client.call_tool(
                    "submit_model_comparison",
                    {
                        "key": "assistant-compare",
                        "source_id": "sales",
                        "models": ["chronos_3_small", "timesfm_2_5"],
                        "horizon": 2,
                        "baseline_period": 1,
                        "max_origins_per_partition": 2,
                    },
                )
            )
            Worker(runtime, JobQueue(ledger)).run_due(T)
            return _payload(
                await client.call_tool(
                    "get_model_comparison",
                    {"comparison_id": submitted["data"]["job_id"]},
                )
            )

    report = asyncio.run(run())
    assert report["ok"] is True, report
    assert report["data"]["descriptive"] is True
    assert [m["model"] for m in report["data"]["models"]] == [
        "chronos_3_small",
        "timesfm_2_5",
    ]
