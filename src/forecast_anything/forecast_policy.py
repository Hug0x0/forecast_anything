"""Product-only forecasting requirements; the generic library remains injectable.

``required_provider`` is the workspace default model. ``admissible`` is the set of
models a forecast may use as its primary output. When it is not given, only the
required provider is admissible, which keeps library callers unchanged.
"""

from collections.abc import Iterable

from .contracts import DomainError, GraphSpec


def admissible_models(
    required_provider: str | None, admissible: Iterable[str] | None = None
) -> frozenset[str]:
    if admissible is not None:
        return frozenset(admissible)
    return frozenset() if required_provider is None else frozenset({required_provider})


def _primary_node(graph: GraphSpec, primary_node_id: str | None) -> str:
    nodes = {node.node_id for node in graph.nodes}
    consumed = {name for node in graph.nodes for name in node.inputs}
    terminals = nodes - consumed
    if primary_node_id is None:
        if "question" in terminals:
            return "question"
        conventional = terminals.intersection({"model", "forecast"})
        if len(conventional) == 1:
            return conventional.pop()
        if not conventional and len(terminals) == 1:
            return next(iter(terminals))
        raise DomainError("ambiguous_primary_output", {})
    if primary_node_id not in terminals:
        raise DomainError("invalid_primary_output", {"node_id": primary_node_id})
    return primary_node_id


def _ancestor_forecasts(graph: GraphSpec, primary_node_id: str) -> list:
    """Forecast nodes feeding the primary output, directly or through operators."""
    nodes = {node.node_id: node for node in graph.nodes}
    seen: set[str] = set()
    pending = [primary_node_id]
    found = []
    while pending:
        name = pending.pop()
        if name in seen or name not in nodes:
            continue
        seen.add(name)
        node = nodes[name]
        if node.kind == "forecast":
            found.append(node)
        pending.extend(node.inputs)
    return found


def validate_primary_provider(
    graph: GraphSpec,
    required_provider: str | None,
    primary_node_id: str | None = None,
    *,
    admissible: Iterable[str] | None = None,
) -> str | None:
    allowed = admissible_models(required_provider, admissible)
    if not allowed:
        return primary_node_id
    resolved = _primary_node(graph, primary_node_id)
    forecasts = _ancestor_forecasts(graph, resolved)
    details = {"provider": required_provider, "admissible": sorted(allowed)}
    if not forecasts:
        raise DomainError("required_forecast_provider", details)
    for node in forecasts:
        if node.config.get("provider") not in allowed:
            raise DomainError("required_forecast_provider", details)
    return resolved


def primary_models(graph: GraphSpec, primary_node_id: str | None) -> frozenset[str]:
    """Models that actually produce the primary output; the checks need these."""
    if primary_node_id is None:
        return frozenset()
    return frozenset(
        node.config.get("provider")
        for node in _ancestor_forecasts(graph, primary_node_id)
    )


def ensure_models_ready(runtime, models: Iterable[str]) -> None:
    for model_id in sorted(set(models)):
        provider = runtime.providers.get(model_id)
        if provider is None:
            if model_id == runtime.required_provider:
                raise DomainError("required_model_unavailable", {"provider": model_id})
            continue
        checker = getattr(provider, "check_model", None)
        if checker is None:
            continue
        status = checker()
        if not status.get("cached") and not status.get("ready"):
            raise DomainError(
                "model_not_prepared",
                {
                    "provider": model_id,
                    "status": status.get("status"),
                    "prepare_command": status.get("prepare_command"),
                },
            )


def ensure_required_model(runtime) -> None:
    if runtime.required_provider is None:
        return
    ensure_models_ready(runtime, {runtime.required_provider})


def _runtime_admissible(runtime) -> frozenset[str]:
    configured = getattr(runtime, "primary_providers", None)
    if configured is not None:
        return frozenset(configured)
    return admissible_models(runtime.required_provider)


def validate_selection(runtime, selection) -> None:
    allowed = _runtime_admissible(runtime)
    if allowed and selection.provider not in allowed:
        raise DomainError(
            "required_forecast_provider",
            {"provider": runtime.required_provider, "admissible": sorted(allowed)},
        )
    ensure_models_ready(runtime, {selection.provider})


def model_readiness(runtime) -> dict:
    required = runtime.required_provider
    if required is None:
        return {"status": "not_required", "ready": False, "cached": False}
    provider = runtime.providers.get(required)
    if provider is None:
        return {"status": "unavailable", "ready": False, "cached": False}
    checker = getattr(provider, "check_model", None)
    if checker is None:
        return {"status": "unverified", "ready": False, "cached": False}
    return checker()


def provider_epoch_context(runtime) -> dict:
    if runtime.required_provider is None:
        return {}
    provider = runtime.providers.get(runtime.required_provider)
    return {
        "required_provider": runtime.required_provider,
        "provider_revision": provider.capabilities().provider_revision
        if provider
        else None,
    }


MODEL_FIELDS = ("id", "label", "status", "ready", "commercial_use", "prepare_command")


def model_catalog_rows(runtime) -> list[dict]:
    """Catalog models the runtime can check, with only readiness fields: no paths or tokens."""
    from .providers.models import MODELS

    rows = []
    for model_id, spec in MODELS.items():
        provider = runtime.providers.get(model_id)
        checker = getattr(provider, "check_model", None)
        if checker is None:
            continue
        report = checker()
        rows.append(
            {
                "id": model_id,
                "label": report.get("label") or spec.label,
                "status": str(report.get("status")),
                "ready": bool(report.get("ready")) or report.get("status") == "cached",
                "commercial_use": spec.commercial_use,
                "prepare_command": str(report.get("prepare_command")),
            }
        )
    return rows
