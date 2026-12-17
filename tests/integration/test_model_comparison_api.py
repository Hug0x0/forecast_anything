"""A model comparison travels the public path: submit, worker, immutable report."""

from test_backtest_api import AUTH, T, setup

from forecast_anything.jobs import JobQueue
from forecast_anything.providers.baseline import SeasonalNaiveProvider
from forecast_anything.worker import Worker


class FakeModel(SeasonalNaiveProvider):
    """A seasonal-naive forecaster presenting itself as a catalog model."""

    def __init__(self, model_id, period, *, status="cached", revision=None):
        super().__init__(period)
        self.revision = revision or f"{model_id}@fake"
        self.model_id = model_id
        self.status = status

    def capabilities(self):
        return (
            super()
            .capabilities()
            .model_copy(
                update={
                    "provider_id": self.model_id,
                    "provider_revision": self.revision,
                }
            )
        )

    def forecast(self, request):
        result = super().forecast(request)
        caps = self.capabilities()
        return result.model_copy(
            update={
                "provider_id": caps.provider_id,
                "provider_revision": caps.provider_revision,
            }
        )

    def check_model(self):
        return {
            "status": self.status,
            "cached": self.status in {"cached", "loaded"},
            "ready": self.status == "loaded",
            "prepare_command": f"forecast-anything model prepare {self.model_id}",
        }

    def release(self):
        pass


def _register_models(runtime, *, chronos_status="cached"):
    runtime.providers["chronos_3_small"] = FakeModel(
        "chronos_3_small", 1, status=chronos_status
    )
    runtime.providers["timesfm_2_5"] = FakeModel("timesfm_2_5", 4)


def _comparison_request(**changes):
    body = {
        "kind": "model_comparison",
        "key": "compare-evidence",
        "source_id": "sales",
        "models": ["chronos_3_small", "timesfm_2_5"],
        "horizon": 2,
        "baseline_period": 1,
        "settings": {"max_origins_per_partition": 2},
    }
    body.update(changes)
    return body


def test_submit_run_and_read_the_descriptive_report(tmp_path):
    ledger, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime)
    accepted = client.post("/v1/jobs", json=_comparison_request())
    assert accepted.status_code == 202, accepted.text
    job_id = accepted.json()["job_id"]

    Worker(runtime, JobQueue(ledger)).run_due(T)
    job = client.get("/v1/jobs/" + job_id, headers=AUTH).json()
    assert job["state"] == "completed", job

    report = client.get("/v1/comparisons/" + job_id, headers=AUTH)
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["comparison_id"] == job_id
    assert body["descriptive"] is True
    assert body["qualifies_watch"] is False
    assert [m["model"] for m in body["models"]] == ["chronos_3_small", "timesfm_2_5"]
    assert body["verdict"] in {
        "lowest_error_confirmed",
        "no_clear_winner",
        "baseline_best",
        "insufficient_evidence",
    }


def test_a_repeated_key_returns_the_same_job(tmp_path):
    _ledger, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime)
    first = client.post("/v1/jobs", json=_comparison_request()).json()
    again = client.post("/v1/jobs", json=_comparison_request()).json()
    assert first["job_id"] == again["job_id"]


def test_an_unprepared_model_is_refused_before_queueing(tmp_path):
    _, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime, chronos_status="missing_dependency")
    refused = client.post("/v1/jobs", json=_comparison_request())
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "model_not_prepared"


def test_one_model_is_a_refused_comparison(tmp_path):
    _, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime)
    refused = client.post(
        "/v1/jobs", json=_comparison_request(models=["chronos_3_small"])
    )
    assert refused.status_code == 422


def test_an_unknown_comparison_is_not_found(tmp_path):
    _, _, _, _, client = setup(tmp_path)
    missing = client.get("/v1/comparisons/absent", headers=AUTH)
    assert missing.status_code == 404


def test_a_repeated_request_replays_even_if_a_model_is_no_longer_ready(tmp_path):
    # review A5: the same key and body return the same job, readiness is not re-checked.
    _ledger, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime)
    first = client.post("/v1/jobs", json=_comparison_request()).json()
    runtime.providers["chronos_3_small"].status = "missing_dependency"
    again = client.post("/v1/jobs", json=_comparison_request())
    assert again.status_code in {200, 202}, again.text
    assert again.json()["job_id"] == first["job_id"]


def test_a_repeated_default_request_replays_even_if_another_model_became_ready(
    tmp_path,
):
    _ledger, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime)
    runtime.providers["timestral"] = FakeModel("timestral", 3)
    runtime.providers["timesfm_2_5"].status = "missing_dependency"
    with_defaults = _comparison_request(models=None)
    first = client.post("/v1/jobs", json=with_defaults)
    assert first.status_code == 202, first.text
    runtime.providers["timesfm_2_5"].status = "cached"
    again = client.post("/v1/jobs", json=with_defaults)
    assert again.status_code in {200, 202}, again.text
    assert again.json()["job_id"] == first.json()["job_id"]


def test_the_same_key_with_a_different_body_is_a_conflict(tmp_path):
    _, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime)
    client.post("/v1/jobs", json=_comparison_request())
    changed = client.post("/v1/jobs", json=_comparison_request(horizon=3))
    assert changed.status_code == 409, changed.text
    assert changed.json()["code"] == "idempotency_conflict"
