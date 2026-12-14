"""Model comparison: verdict rules, model selection, one read per run, resume and isolation."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from backtest_fixtures import START, revision, rows

from forecast_anything.comparison import service
from forecast_anything.comparison.contracts import VERDICTS, ModelComparisonRequest
from forecast_anything.comparison.planning import prepare_plans, select_models
from forecast_anything.comparison.store import ComparisonStore
from forecast_anything.contracts import BacktestSettings, DomainError
from forecast_anything.providers.baseline import SeasonalNaiveProvider
from forecast_anything.runtime import Runtime
from forecast_anything.store import Ledger

ORIGINS_PER_PARTITION = 12


# End to end on the real backtest engine, with model doubles.


class FakeModel(SeasonalNaiveProvider):
    """A seasonal-naive forecaster that presents itself as a catalog model."""

    def __init__(self, model_id, period, *, status="cached", fail=False, revision=None):
        super().__init__(period)
        self.revision = revision or f"{model_id}@fake"
        self.model_id = model_id
        self.status = status
        self.fail = fail
        self.released = 0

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
        if self.fail:
            raise DomainError("model_inference_failed", {"provider_id": self.model_id})
        result = super().forecast(request)
        caps = self.capabilities()
        return result.model_copy(
            update={
                "provider_id": caps.provider_id,
                "provider_revision": caps.provider_revision,
            }
        )

    def check_model(self):
        ready = self.status == "loaded"
        return {
            "status": self.status,
            "cached": self.status in {"cached", "loaded"},
            "ready": ready,
            "prepare_command": f"forecast-anything model prepare {self.model_id}",
        }

    def release(self):
        self.released += 1


def _runtime(tmp_path, providers, default="chronos_3_small"):
    ledger = Ledger(tmp_path / "comparison.db")
    providers = {"seasonal_naive": SeasonalNaiveProvider(1), **providers}
    return Runtime(
        ledger,
        providers,
        {},
        lambda: START + timedelta(days=200),
        required_provider=default,
    )


def _request(models=("chronos_3_small", "timesfm_2_5")):
    return ModelComparisonRequest(
        kind="model_comparison",
        key="comparison-key",
        source_id="sales",
        models=models,
        horizon=2,
        baseline_period=1,
        settings=BacktestSettings(max_origins_per_partition=ORIGINS_PER_PARTITION),
    )


def _job(job_id, request, models):
    return SimpleNamespace(
        job_id=job_id,
        key=request.key,
        guard=None,
        payload={
            "request": request.model_dump(mode="json"),
            "models": list(models),
            "source_revision": "revision-1",
        },
    )


def _catalog():
    return SimpleNamespace(get=lambda source_id: revision())


@pytest.fixture
def read_counter(monkeypatch):
    calls = []

    def read(spec, **kwargs):
        calls.append(spec.source_id)
        return rows(120)

    monkeypatch.setattr(service, "read_observations", read)
    return calls


def test_comparison_reads_the_source_once_and_persists_a_descriptive_report(
    tmp_path, read_counter
):
    chronos, timesfm = FakeModel("chronos_3_small", 1), FakeModel("timesfm_2_5", 4)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": timesfm})
    request = _request()
    result = service.execute_job(
        runtime,
        _catalog(),
        _job("job-1", request, request.models),
        START + timedelta(days=200),
    )

    assert read_counter == ["sales"]
    report = ComparisonStore(runtime.ledger).get_report("job-1")
    assert result == {"comparison_id": "job-1", "verdict": report.verdict}
    assert report.descriptive is True and report.qualifies_watch is False
    assert [entry.model for entry in report.models] == [
        "chronos_3_small",
        "timesfm_2_5",
    ]
    assert all(entry.status == "completed" for entry in report.models)
    assert report.verdict in VERDICTS


def test_non_default_models_are_released_after_their_run(tmp_path, read_counter):
    chronos, timesfm = FakeModel("chronos_3_small", 1), FakeModel("timesfm_2_5", 4)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": timesfm})
    request = _request()
    service.execute_job(
        runtime,
        _catalog(),
        _job("job-2", request, request.models),
        START + timedelta(days=200),
    )
    assert timesfm.released == 1
    assert chronos.released == 0  # the workspace default stays loaded


def test_a_retry_resumes_from_stored_plans_without_reading_the_source(
    tmp_path, read_counter
):
    chronos, timesfm = FakeModel("chronos_3_small", 1), FakeModel("timesfm_2_5", 4)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": timesfm})
    request = _request()
    job = _job("job-3", request, request.models)
    service.execute_job(runtime, _catalog(), job, START + timedelta(days=200))
    first = ComparisonStore(runtime.ledger).get_report("job-3")

    service.execute_job(runtime, _catalog(), job, START + timedelta(days=300))
    assert read_counter == ["sales"]  # the second run read nothing
    assert ComparisonStore(runtime.ledger).get_report("job-3") == first


def test_a_failing_model_is_reported_and_the_others_still_run(tmp_path, read_counter):
    chronos = FakeModel("chronos_3_small", 1)
    broken = FakeModel("timesfm_2_5", 4, fail=True)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": broken})
    request = _request()
    service.execute_job(
        runtime,
        _catalog(),
        _job("job-4", request, request.models),
        START + timedelta(days=200),
    )

    report = ComparisonStore(runtime.ledger).get_report("job-4")
    by_name = {entry.model: entry for entry in report.models}
    assert by_name["chronos_3_small"].status == "completed"
    assert by_name["timesfm_2_5"].status == "failed"
    assert by_name["timesfm_2_5"].error_code == "execution_error"
    # The verdict uses only the successful model's origins, so the broken model cannot win.
    assert report.verdict in VERDICTS
    assert report.winner != "timesfm_2_5"


def test_an_unprepared_model_fails_alone_and_the_others_still_run(
    tmp_path, read_counter
):
    chronos = FakeModel("chronos_3_small", 1)
    cold = FakeModel("timesfm_2_5", 4, status="missing_dependency")
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": cold})
    request = _request()
    service.execute_job(
        runtime,
        _catalog(),
        _job("job-5", request, request.models),
        START + timedelta(days=200),
    )
    report = ComparisonStore(runtime.ledger).get_report("job-5")
    by_name = {entry.model: entry for entry in report.models}
    assert by_name["timesfm_2_5"].status == "failed"
    assert by_name["timesfm_2_5"].error_code == "model_not_prepared"
    assert by_name["chronos_3_small"].status == "completed"
    assert read_counter == ["sales"]


def test_default_selection_needs_two_ready_catalog_models(tmp_path):
    runtime = _runtime(
        tmp_path,
        {
            "chronos_3_small": FakeModel("chronos_3_small", 1, status="cached"),
            "timesfm_2_5": FakeModel("timesfm_2_5", 4, status="missing_dependency"),
        },
    )
    with pytest.raises(DomainError) as error:
        select_models(runtime, None)
    assert error.value.code == "insufficient_comparison_models"
    assert error.value.details["ready"] == ["chronos_3_small"]
    assert any("timesfm_2_5" in command for command in error.value.details["prepare"])


def test_timesfm_3_joins_only_when_named(tmp_path):
    runtime = _runtime(
        tmp_path,
        {
            "chronos_3_small": FakeModel("chronos_3_small", 1),
            "timesfm_2_5": FakeModel("timesfm_2_5", 4),
            "timesfm_3": FakeModel("timesfm_3", 4, status="missing_dependency"),
        },
    )
    assert "timesfm_3" not in select_models(runtime, None)
    with pytest.raises(DomainError, match="model_not_prepared"):
        select_models(runtime, ("chronos_3_small", "timesfm_3"))


def test_plans_share_the_same_data_origins_and_rule(tmp_path):
    runtime = _runtime(
        tmp_path,
        {
            "chronos_3_small": FakeModel("chronos_3_small", 1),
            "timesfm_2_5": FakeModel("timesfm_2_5", 4),
        },
    )
    plans = prepare_plans(
        runtime,
        "job-6",
        revision(),
        rows(120),
        ("chronos_3_small", "timesfm_2_5"),
        _request(),
        START + timedelta(days=200),
        "v2",
    )
    first, second = plans.values()
    assert first.archive == second.archive
    assert [o.target_start for o in first.origins] == [
        o.target_start for o in second.origins
    ]
    assert first.backtest_id != second.backtest_id
    assert first.settings == second.settings


def test_the_automatic_comparison_counts_one_model_per_revision(tmp_path):
    # In a 123M area the `timestral` and `timestral_123m` IDs are the same model.
    runtime = _runtime(
        tmp_path,
        {
            "chronos_3_small": FakeModel("chronos_3_small", 1),
            "timesfm_2_5": FakeModel("timesfm_2_5", 4),
            "timestral": FakeModel("timestral", 3, revision="same-123m"),
            "timestral_123m": FakeModel("timestral_123m", 3, revision="same-123m"),
        },
    )
    chosen = select_models(runtime, None)
    assert "timestral" in chosen and "timestral_123m" not in chosen
    assert len(chosen) == 3


def test_asking_for_the_same_revision_twice_is_a_clear_error(tmp_path):
    runtime = _runtime(
        tmp_path,
        {
            "chronos_3_small": FakeModel("chronos_3_small", 1),
            "timestral": FakeModel("timestral", 3, revision="same-123m"),
            "timestral_123m": FakeModel("timestral_123m", 3, revision="same-123m"),
        },
    )
    with pytest.raises(DomainError, match="duplicate_model_revision"):
        select_models(runtime, ("timestral", "timestral_123m"))


def test_only_catalog_models_can_be_compared(tmp_path):
    # review A6: seasonal_naive and other non-catalog providers are refused by name.
    runtime = _runtime(
        tmp_path,
        {
            "chronos_3_small": FakeModel("chronos_3_small", 1),
            "timesfm_2_5": FakeModel("timesfm_2_5", 4),
        },
    )
    with pytest.raises(DomainError, match="unknown_model"):
        select_models(runtime, ("chronos_3_small", "seasonal_naive"))


def test_a_model_that_fails_everywhere_reports_its_real_cause(tmp_path, read_counter):
    chronos = FakeModel("chronos_3_small", 1)
    broken = FakeModel("timesfm_2_5", 4, fail=True)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": broken})
    request = _request()
    service.execute_job(
        runtime,
        _catalog(),
        _job("job-7", request, request.models),
        START + timedelta(days=200),
    )
    report = ComparisonStore(runtime.ledger).get_report("job-7")
    failed = next(entry for entry in report.models if entry.model == "timesfm_2_5")
    # The backtest engine records a failed origin as execution_error.
    assert failed.error_code == "execution_error"


def test_a_model_that_stops_being_ready_after_queueing_does_not_stop_the_others(
    tmp_path, read_counter
):
    chronos = FakeModel("chronos_3_small", 1)
    timesfm = FakeModel("timesfm_2_5", 4)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": timesfm})
    request = _request()
    job = _job("job-8", request, request.models)
    chronos.status = "missing_dependency"
    service.execute_job(runtime, _catalog(), job, START + timedelta(days=200))
    report = ComparisonStore(runtime.ledger).get_report("job-8")
    by_name = {entry.model: entry for entry in report.models}
    assert by_name["chronos_3_small"].status == "failed"
    assert by_name["chronos_3_small"].error_code == "model_not_prepared"
    assert by_name["timesfm_2_5"].status == "completed"
    assert report.verdict == "insufficient_models"


def test_each_partition_reports_coverage_and_origin_counts(tmp_path, read_counter):
    chronos = FakeModel("chronos_3_small", 1)
    timesfm = FakeModel("timesfm_2_5", 4)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": timesfm})
    request = _request()
    service.execute_job(
        runtime,
        _catalog(),
        _job("job-9", request, request.models),
        START + timedelta(days=200),
    )
    report = ComparisonStore(runtime.ledger).get_report("job-9")
    for entry in report.models:
        assert len(entry.partitions) == 3
        for partition in entry.partitions:
            assert partition.excluded >= 0 and partition.failed >= 0
            assert partition.interval_cells is not None
            assert (
                partition.interval_coverage is None
                or 0.0 <= partition.interval_coverage <= 1.0
            )


def test_a_report_with_timesfm_3_states_non_commercial_use(tmp_path, read_counter):
    chronos = FakeModel("chronos_3_small", 1)
    timesfm3 = FakeModel("timesfm_3", 4)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_3": timesfm3})
    request = _request(models=("chronos_3_small", "timesfm_3"))
    service.execute_job(
        runtime,
        _catalog(),
        _job("job-10", request, request.models),
        START + timedelta(days=200),
    )
    report = ComparisonStore(runtime.ledger).get_report("job-10")
    assert any("Non-commercial use only" in text for text in report.assumptions)


def test_insufficient_evidence_says_how_many_origins_there_are_and_how_to_get_more(
    tmp_path, monkeypatch
):
    # review-2 A4: a short history gives a clear reason and a way out; the threshold stays at 10.
    monkeypatch.setattr(service, "read_observations", lambda spec, **kwargs: rows(40))
    chronos = FakeModel("chronos_3_small", 1)
    timesfm = FakeModel("timesfm_2_5", 4)
    runtime = _runtime(tmp_path, {"chronos_3_small": chronos, "timesfm_2_5": timesfm})
    request = _request()
    service.execute_job(
        runtime,
        _catalog(),
        _job("job-11", request, request.models),
        START + timedelta(days=200),
    )
    report = ComparisonStore(runtime.ledger).get_report("job-11")
    assert report.verdict == "insufficient_evidence"
    note = " ".join(report.assumptions)
    assert "origins" in note and "at least 10" in note
    assert "horizon" in note and "history" in note
