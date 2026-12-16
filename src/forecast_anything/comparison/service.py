"""Execute a model comparison: one capture, one plan per model, one immutable report.

Each model runs through the ordinary backtest engine, one after another. A model
that fails keeps its error in the report and the others still run. A retry
resumes from stored plans and never reads the source again when a plan exists.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from ..backtesting.contracts import BacktestPlan, OriginOutcome
from ..backtesting.coverage import interval_coverage_by_partition, scored_cells_reader
from ..backtesting.planning import BACKTEST_SOURCE_KINDS, actuals_from_archive
from ..backtesting.runner import execute_backtest
from ..backtesting.store import BacktestStore
from ..contracts import DomainError
from ..evaluation.metrics import CURRENT_SCORING
from ..forecast_policy import ensure_models_ready
from ..sources.profiling import read_observations
from .contracts import (
    ComparisonModel,
    ComparisonPartition,
    ModelComparisonReport,
    ModelComparisonRequest,
)
from .planning import BASELINE, model_backtest_id, prepare_plans, select_models
from .store import ComparisonStore
from .verdict import ModelOutcomes, common_ordinals, decide, partition_metrics

PARTITIONS = ("exploration", "selection", "final")
MAX_ROWS = 100000


def _existing_plans(
    store: BacktestStore, job_id: str, models
) -> dict[str, BacktestPlan]:
    found = {}
    for model_id in models:
        try:
            found[model_id] = store.get_plan(model_backtest_id(job_id, model_id))
        except DomainError as error:
            if error.code != "not_found":
                raise
    return found


def _capture(
    revision, existing: dict[str, BacktestPlan], now: datetime, secret_resolver
):
    """Observations and capture instant: from a stored plan when one exists."""
    if existing:
        archive = next(iter(existing.values())).archive
        if archive.source_revision != revision.revision:
            raise DomainError("source_revision_changed", {})
        return archive.observations, archive.captured_at
    observations = read_observations(
        revision.spec, secret_resolver=secret_resolver, max_rows=MAX_ROWS
    )
    return observations, now


def _real_cause(store, backtest_id: str) -> str | None:
    """The most common reason an origin was not evaluated, if any was recorded."""
    reasons = Counter(
        origin.reason_code
        for partition in _outcomes(store, backtest_id).values()
        for origin in partition.values()
        if origin.status != "evaluated" and origin.reason_code
    )
    return reasons.most_common(1)[0][0] if reasons else None


def _run_model(runtime, store, plan, lease_guard, default_model):
    provider = runtime.providers.get(plan.selection.provider)
    try:
        report = execute_backtest(runtime, store, plan, lease_guard=lease_guard)
    except DomainError as error:
        if error.code == "lease_lost":
            raise
        return {"status": "failed", "error_code": error.code, "report": None}
    finally:
        # The default stays loaded for the next comparison; other models are freed.
        release = getattr(provider, "release", None)
        if release is not None and plan.selection.provider != default_model:
            release()
    if report.status != "completed":
        cause = _real_cause(store, report.backtest_id) or "insufficient_evidence"
        return {"status": "failed", "error_code": cause, "report": report}
    return {"status": "completed", "error_code": None, "report": report}


def _outcomes(
    store: BacktestStore, backtest_id: str
) -> dict[str, dict[int, OriginOutcome]]:
    by_partition: dict[str, dict[int, OriginOutcome]] = {p: {} for p in PARTITIONS}
    offset = 0
    while True:
        page = store.list_origins(backtest_id, offset=offset, limit=50)
        for origin in page.origins:
            by_partition[origin.partition][origin.ordinal] = origin
        if page.next_offset is None:
            return by_partition
        offset = page.next_offset


def _model_label(runtime, model_id: str) -> str:
    """The name of the provider that ran, so a 123M run is not called 28M (review-2 A3)."""
    from ..providers.models import MODELS

    provider = runtime.providers.get(model_id)
    checker = getattr(provider, "check_model", None)
    if checker is not None:
        label = checker().get("label")
        if isinstance(label, str) and label:
            return label
    return MODELS[model_id].label if model_id in MODELS else model_id


def _report(
    runtime, job_id, request, revision, captured_at, models, runs, store
) -> ModelComparisonReport:
    successful = []
    entries = []
    for model_id in models:
        run = runs[model_id]
        if run["status"] != "completed":
            entries.append(
                ComparisonModel(
                    model=model_id,
                    status="failed",
                    error_code=run["error_code"],
                    backtest_id=model_backtest_id(job_id, model_id),
                )
            )
            continue
        backtest_id = run["report"].backtest_id
        successful.append(
            ModelOutcomes(
                model_id,
                _outcomes(store, backtest_id),
                label=_model_label(runtime, model_id),
            )
        )
        entries.append(
            ComparisonModel(model=model_id, status="completed", backtest_id=backtest_id)
        )
    decision = decide(successful)
    partitions_by_model: dict[str, list[ComparisonPartition]] = {}
    if successful:
        for partition in PARTITIONS:
            ordinals = common_ordinals(successful, partition)
            metrics = partition_metrics(successful, partition, ordinals)
            for model_id, values in metrics.items():
                if model_id == BASELINE:
                    continue
                partitions_by_model.setdefault(model_id, []).append(
                    _partition(
                        partition,
                        len(ordinals),
                        values,
                        metrics.get(BASELINE, {}).get("model_mae"),
                    )
                )
    runs_by_model = {m.model: runs[m.model] for m in successful}
    for outcome in successful:
        scores, coverage = _own_partitions(
            store, runs_by_model[outcome.model], outcome.by_partition
        )
        partitions_by_model[outcome.model] = [
            _enrich(item, scores.get(item.partition), coverage.get(item.partition))
            for item in partitions_by_model.get(outcome.model, [])
        ]
    entries = [
        entry.model_copy(
            update={"partitions": tuple(partitions_by_model.get(entry.model, ()))}
        )
        for entry in entries
    ]
    notes = []
    if decision["verdict"] == "insufficient_evidence" and successful:
        selection_count = len(common_ordinals(successful, "selection"))
        final_count = len(common_ordinals(successful, "final"))
        notes.append(
            f"Held-out origins evaluated by every model: {selection_count} in the selection period "
            f"and {final_count} in the final period. Each period needs at least 10. A shorter horizon "
            "or a longer history gives more origins; the threshold does not change."
        )
    if "timesfm_3" in models:
        notes.append(
            "TimesFM 3 results: Non-commercial use only. Do not use them for business decisions, client work or production systems."
        )
    return ModelComparisonReport(
        comparison_id=job_id,
        source_id=request.source_id,
        source_revision=revision.revision,
        captured_at=captured_at,
        horizon=request.horizon,
        baseline_period=request.baseline_period,
        settings=request.settings,
        models=tuple(entries),
        verdict=decision["verdict"],
        winner=decision["winner"],
        verdict_text=decision["verdict_text"],
        assumptions=(
            "Descriptive comparison: it qualifies no watch and changes no default.",
            "Scores use held-out origins that every successful model evaluated.",
            *notes,
        ),
    )


def _own_partitions(store, run, by_partition):
    """This model's own counts and interval coverage, read from its stored backtest."""
    report = run["report"]
    reader = scored_cells_reader(store.ledger, report)
    origins = [
        origin for partition in by_partition.values() for origin in partition.values()
    ]
    cells = {
        origin.ordinal: reader(origin)
        for origin in origins
        if origin.status == "evaluated"
    }
    coverage = {
        item.partition: item for item in interval_coverage_by_partition(origins, cells)
    }
    scores = {item.partition: item for item in report.partitions}
    return scores, coverage


def _enrich(item, score, coverage):
    update: dict[str, object] = {}
    if score is not None:
        update.update(
            planned=score.planned,
            evaluated=score.evaluated,
            excluded=score.excluded,
            failed=score.failed,
            insufficient=score.insufficient,
        )
    if coverage is not None:
        update.update(
            covered_cells=coverage.covered_cells,
            interval_cells=coverage.interval_cells,
            interval_coverage=coverage.interval_coverage,
        )
    return item.model_copy(update=update)


def _partition(partition, common, values, baseline_mae):
    model_mae = values["model_mae"]
    relative = None
    if model_mae is not None and baseline_mae not in (None, 0):
        relative = model_mae / baseline_mae
    return ComparisonPartition(
        partition=partition,
        common_origins=common,
        model_mae=model_mae,
        baseline_mae=baseline_mae,
        relative_mae=relative,
    )


def comparison_payload(runtime, catalog, request: ModelComparisonRequest) -> dict:
    """Validate and freeze what a submission means; readiness is checked before queueing."""
    revision = catalog.get(request.source_id)
    if revision.spec.kind not in BACKTEST_SOURCE_KINDS:
        raise DomainError("unsupported_backtest_source", {})
    models = select_models(runtime, request.models)
    return {
        "kind": "model_comparison",
        "request": request.model_dump(mode="json"),
        "models": list(models),
        "source_revision": revision.revision,
    }


def execute_job(runtime, catalog, job, now: datetime, *, secret_resolver=None) -> dict:
    request = ModelComparisonRequest.model_validate(job.payload["request"])
    models = tuple(job.payload["models"])
    revision = catalog.get(request.source_id)
    if revision.revision != job.payload["source_revision"]:
        raise DomainError("source_revision_changed", {})
    store = BacktestStore(runtime.ledger)
    existing = _existing_plans(store, job.job_id, models)
    if len(existing) < len(models):
        observations, captured_at = _capture(revision, existing, now, secret_resolver)
        missing = tuple(m for m in models if m not in existing)
        fresh = prepare_plans(
            runtime,
            job.job_id,
            revision,
            observations,
            missing,
            request,
            captured_at,
            CURRENT_SCORING,
        )
        for plan in fresh.values():
            # Persist the actuals and every plan before any inference: the archive is then frozen.
            actuals = actuals_from_archive(plan.archive)
            if actuals.snapshot_id != plan.actuals_snapshot_id:
                raise DomainError("invalid_backtest_actuals", {})
            runtime.ledger.put_snapshot(actuals, lease_guard=job.guard)
            store.put_plan(plan, lease_guard=job.guard)
        existing = {
            **existing,
            **{m: store.get_plan(p.backtest_id) for m, p in fresh.items()},
        }
    else:
        captured_at = next(iter(existing.values())).archive.captured_at
    default_model = runtime.required_provider
    runs = {}
    for model_id in models:
        try:
            # A model may stop being ready after queueing: it fails alone, others run.
            ensure_models_ready(runtime, [model_id])
        except DomainError as error:
            runs[model_id] = {
                "status": "failed",
                "error_code": error.code,
                "report": None,
            }
            continue
        runs[model_id] = _run_model(
            runtime, store, existing[model_id], job.guard, default_model
        )
    report = _report(
        runtime, job.job_id, request, revision, captured_at, models, runs, store
    )
    ComparisonStore(runtime.ledger).put_report(report, lease_guard=job.guard)
    return {"comparison_id": job.job_id, "verdict": report.verdict}
