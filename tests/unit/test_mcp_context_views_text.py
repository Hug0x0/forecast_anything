"""Open-context-view text in English, and the optional browser link."""

import asyncio

import httpx
from mcp_tool_fixtures import SELECTION, connected

from forecast_anything.mcp_adapter.agent_descriptions import DESCRIPTIONS
from forecast_anything.mcp_adapter.catalog import CATALOG, ESSENTIAL

RUN = {
    "run_id": "run-1",
    "primary_node_id": "model",
    "baseline_node_id": "baseline",
    "graph_id": "graph",
    "graph_version": 1,
    "as_of": "2026-10-23T12:00:00Z",
    "state": "completed",
    "snapshot_ids": [],
    "snapshot_ids_truncated": False,
    "providers": [],
    "providers_truncated": False,
    "points": [
        {
            "node_id": "model",
            "series_id": "sales",
            "timestamp": "2026-10-24T00:00:00Z",
            "unit": "count",
            "representation": "point",
            "point": 23,
            "quantiles": {},
            "quantiles_truncated": False,
            "sample_count": 0,
        },
        {
            "node_id": "baseline",
            "series_id": "sales",
            "timestamp": "2026-10-24T00:00:00Z",
            "unit": "count",
            "representation": "point",
            "point": 22,
            "quantiles": {},
            "quantiles_truncated": False,
            "sample_count": 0,
        },
    ],
    "total_point_count": 2,
    "truncated": False,
}


def _partition(name, planned, evaluated, **scores):
    return {
        "partition": name,
        "planned": planned,
        "evaluated": evaluated,
        "excluded": planned - evaluated,
        "matched_count": evaluated,
        **scores,
    }


REPORT = {
    "summary": {
        "backtest_id": "backtest-1",
        "report_id": "report-1",
        "source_id": "sales",
        "source_revision": "rev-1",
        "captured_at": "2026-12-07T10:00:00Z",
        "status": "completed",
        "selection": SELECTION,
        "frequency": "1d",
        "partitions": [
            _partition(
                "exploration",
                1,
                0,
                relative_mae_reason="no_matched_cells",
            ),
            _partition(
                "selection",
                2,
                2,
                model_mae=1.0,
                baseline_mae=4.0,
                relative_mae=0.25,
                relative_mae_reason=None,
            ),
            _partition(
                "final",
                2,
                2,
                model_mae=1.0,
                baseline_mae=2.0,
                relative_mae=0.5,
                relative_mae_reason=None,
            ),
        ],
        "partition_interval_coverage": [
            {
                "partition": "exploration",
                "covered_cells": 0,
                "interval_cells": 0,
                "interval_coverage": None,
                "interval_coverage_reason": "no_evaluated_origins",
            },
            {
                "partition": "selection",
                "covered_cells": 2,
                "interval_cells": 2,
                "interval_coverage": 1.0,
                "interval_coverage_reason": None,
            },
            {
                "partition": "final",
                "covered_cells": 1,
                "interval_cells": 2,
                "interval_coverage": 0.5,
                "interval_coverage_reason": None,
            },
        ],
        "final_comparison": "model_lower_mae",
        "verdict_text": "Lower error than the weekly seasonal baseline",
        "relative_mae": 0.5,
        "relative_mae_reason": None,
        "metric_definition": "MAE is mean absolute error on matched evaluated cells.",
        "interpretation_limit": "These scores describe only the recorded matched cells.",
        "final_origin_points": [],
        "assumptions": [],
        "unscored_origins": [],
        "scored_lead_steps": [1],
    }
}


def _responder(paths, seen):
    def respond(request):
        seen.append(request.url.path)
        if request.url.path in paths:
            return httpx.Response(200, json=paths[request.url.path])
        return httpx.Response(404, json={})

    return respond


def test_run_view_without_browser_url_has_no_link_and_english_text(monkeypatch):
    seen = []

    async def check():
        async with connected(
            monkeypatch,
            _responder({"/v1/runs/run-1/presentation": RUN}, seen),
        ) as client:
            result = await client.call_tool(
                "open_context_view", {"kind": "run", "resource_id": "run-1"}
            )
            assert not result.is_error
            data = result.structured_content["data"]
            assert data["browser_link"] is None
            assert data["presentation"]["run_id"] == "run-1"
            text = result.content[0].text
            assert text.startswith(
                "First forecast point: 23.0 count for 2026-10-24T00:00:00+00:00"
            )
            assert "baseline 22" in text
            assert "all available points included" in text
            assert text.endswith("ID run-1.")
            assert "http" not in text

    asyncio.run(check())
    # No browser origin means no workspace or identity lookup.
    assert seen == ["/v1/runs/run-1/presentation"]


def test_report_view_text_is_english_and_gives_relative_mae_and_coverage(
    monkeypatch,
):
    seen = []

    async def check():
        async with connected(
            monkeypatch,
            _responder({"/v1/reports/report-1/presentation": REPORT}, seen),
        ) as client:
            result = await client.call_tool(
                "open_context_view", {"kind": "report", "resource_id": "report-1"}
            )
            assert not result.is_error
            assert result.structured_content["data"]["browser_link"] is None
            text = result.content[0].text
            assert text.startswith("Historical comparison: completed; horizon 2;")
            assert "final relative MAE 0.5 (model_lower_mae)" in text
            assert "final interval coverage 1 of 2" in text
            assert "ID report-1." in text
            assert "Open in browser" not in text

    asyncio.run(check())
    assert seen == ["/v1/reports/report-1/presentation"]


def test_report_view_with_browser_url_keeps_link_in_text(monkeypatch):
    def respond(request):
        if request.url.path == "/v1/workspace":
            return httpx.Response(200, json={"workspace_id": "c" * 32})
        if request.url.path == "/v1/resource-identities/report/report-1":
            return httpx.Response(
                200, json={"kind": "report", "resource_id": "report-1"}
            )
        if request.url.path == "/v1/reports/report-1/presentation":
            return httpx.Response(200, json=REPORT)
        return httpx.Response(404, json={})

    async def check():
        async with connected(monkeypatch, respond) as client:
            result = await client.call_tool(
                "open_context_view",
                {
                    "kind": "report",
                    "resource_id": "report-1",
                    "browser_url": "http://127.0.0.1:4173",
                },
            )
            link = result.structured_content["data"]["browser_link"]
            assert link["url"] == (
                f"http://127.0.0.1:4173/#/w/{'c' * 32}/report/report-1"
            )
            assert f"Open in browser: {link['url']}" in result.content[0].text

    asyncio.run(check())


def test_too_large_presentation_without_browser_url_says_how_to_get_a_link(
    monkeypatch,
):
    def respond(request):
        if request.url.path == "/v1/runs/run-1/presentation":
            return httpx.Response(200, content=b"x" * (1024 * 1024 + 1))
        return httpx.Response(404, json={})

    async def check():
        async with connected(monkeypatch, respond) as client:
            result = await client.call_tool(
                "open_context_view", {"kind": "run", "resource_id": "run-1"}
            )
            assert not result.is_error
            data = result.structured_content["data"]
            assert data["browser_link"] is None
            assert data["unavailable_reason"] == "response_too_large"
            text = result.content[0].text
            # No console origin is invited: the text only says a link needs the console.
            assert "optional local console" in text
            assert "browser_url" not in text
            assert "ask" not in text.lower()
            assert len(result.model_dump_json(by_alias=True).encode()) <= 65536

    asyncio.run(check())


def test_browser_url_is_optional_only_for_the_context_view():
    view = CATALOG["open_context_view"].schema().input_schema
    assert view["required"] == ["kind", "resource_id"]
    assert "browser_url" in view["properties"]
    link = CATALOG["get_browser_link"].schema().input_schema
    assert "browser_url" in link["required"]


def test_open_context_view_is_essential_and_names_the_report_id():
    assert "open_context_view" in ESSENTIAL
    description = DESCRIPTIONS["open_context_view"]
    assert "report_id that summarize_backtest returns" in description
    assert "run_id" in description
