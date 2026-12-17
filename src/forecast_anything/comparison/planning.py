"""Model selection and per-model plans: one observation read, one capture instant."""

from __future__ import annotations

from hashlib import sha256

from ..backtesting.contracts import BacktestPlan
from ..backtesting.planning import prepare_backtest
from ..contracts import Capabilities, DomainError, ForecastSelection
from ..forecast_policy import ensure_models_ready
from ..providers.models import MODELS, model_spec
from .contracts import MIN_MODELS, ModelComparisonRequest

BASELINE = "seasonal_naive"
READY = {"cached", "loaded"}


def _is_ready(runtime, model_id: str) -> bool:
    provider = runtime.providers.get(model_id)
    if provider is None or not hasattr(provider, "check_model"):
        return False
    return provider.check_model()["status"] in READY


def _revision(runtime, model_id: str) -> str:
    return runtime.providers[model_id].capabilities().provider_revision


def select_models(runtime, requested: tuple[str, ...] | None) -> tuple[str, ...]:
    """Requested models, or the ready defaults. Every chosen model must be ready now.

    Two IDs with the same provider revision are the same model (a 123M area has
    `timestral` and `timestral_123m`): the automatic set keeps the first, a
    requested pair is refused.
    """
    if requested is None:
        candidates = [m for m, spec in MODELS.items() if spec.in_default_comparison]
        ready = tuple(m for m in candidates if _is_ready(runtime, m))
        seen: set[str] = set()
        unique = []
        for model_id in ready:
            revision = _revision(runtime, model_id)
            if revision not in seen:
                seen.add(revision)
                unique.append(model_id)
        ready = tuple(unique)
        if len(ready) < MIN_MODELS:
            raise DomainError(
                "insufficient_comparison_models",
                {
                    "ready": list(ready),
                    "minimum": MIN_MODELS,
                    "prepare": [
                        MODELS[m].prepare_command for m in candidates if m not in ready
                    ],
                },
            )
        return ready
    for model_id in requested:
        model_spec(model_id)  # only catalog IDs; others get unknown_model
        if model_id not in runtime.providers:
            raise DomainError("unknown_provider", {"provider": model_id})
    revisions = [_revision(runtime, m) for m in requested]
    if len(set(revisions)) != len(revisions):
        raise DomainError("duplicate_model_revision", {"models": list(requested)})
    ensure_models_ready(runtime, requested)
    return tuple(requested)


def model_backtest_id(job_id: str, model_id: str) -> str:
    return sha256(f"{job_id}\n{model_id}".encode()).hexdigest()


def _contracts(runtime, model_id: str) -> dict[str, Capabilities]:
    names = {model_id, BASELINE}
    return {
        name: Capabilities.model_validate_json(
            runtime.providers[name].capabilities().model_dump_json()
        )
        for name in names
    }


def prepare_plans(
    runtime,
    job_id: str,
    revision,
    observations,
    models: tuple[str, ...],
    request: ModelComparisonRequest,
    captured_at,
    scoring_version: str,
) -> dict[str, BacktestPlan]:
    """Freeze the same data, origins and rule for every model; no inference here."""
    plans = {}
    for model_id in models:
        selection = ForecastSelection(
            provider=model_id,
            horizon=request.horizon,
            baseline_period=request.baseline_period,
        )
        plans[model_id] = prepare_backtest(
            model_backtest_id(job_id, model_id),
            revision,
            observations,
            selection,
            request.settings,
            captured_at,
            provider_contracts=_contracts(runtime, model_id),
            scoring_version=scoring_version,
        )
    return plans
