"""Two identical configured forecasts with different keys are both accepted (review-2 A5)."""

from mcp_processes import LocalWorkspace, source_spec
from test_configured_missing_day import ISSUED, _daily_history_with_gap, _wait_for_job

SELECTION = {
    "provider": "pipeline",
    "options": {
        "members": ["seasonal_naive"],
        "strategy": "mean",
        "residual_correction": False,
        "calibration": "none",
    },
    "horizon": 7,
    "baseline_period": 7,
}


def _configured(snapshot_id, key):
    return {
        "kind": "configured_run",
        "key": key,
        "source_id": "sales",
        "snapshot_id": snapshot_id,
        "selection": SELECTION,
    }


def test_the_same_configured_forecast_under_two_keys_is_accepted_twice(tmp_path):
    workspace = LocalWorkspace(tmp_path)
    workspace.history.write_text(_daily_history_with_gap())
    workspace.set_clock(ISSUED)
    with workspace:
        registration = workspace.post("/v1/sources", source_spec(workspace))
        snapshot_id = _wait_for_job(workspace, registration["job_id"])["result"][
            "source_snapshot_ids"
        ][0]
        first = workspace.post("/v1/jobs", _configured(snapshot_id, "configured-first"))
        assert first.get("job_id"), first
        _wait_for_job(workspace, first["job_id"])
        second = workspace.post(
            "/v1/jobs", _configured(snapshot_id, "configured-second")
        )
        assert second.get("job_id"), second
        assert second["job_id"] != first["job_id"]
        done = _wait_for_job(workspace, second["job_id"])
        assert done["state"] == "completed", done


def test_a_genuinely_different_graph_under_the_same_identity_is_still_refused():
    from forecast_anything.api.service_jobs import same_graph
    from forecast_anything.contracts import GraphSpec, Node

    base = GraphSpec(
        graph_id="g",
        version=1,
        nodes=(
            Node(
                node_id="source",
                kind="source",
                inputs=(),
                config={"source_id": "sales"},
            ),
            Node(
                node_id="forecast",
                kind="forecast",
                inputs=("source",),
                config={"provider": "seasonal_naive"},
            ),
        ),
    )
    changed = base.model_copy(
        update={
            "nodes": (
                base.nodes[0],
                Node(
                    node_id="forecast",
                    kind="forecast",
                    inputs=("source",),
                    config={"provider": "ets"},
                ),
            )
        }
    )
    assert same_graph(base, base.model_copy(deep=True))
    assert not same_graph(base, changed)
