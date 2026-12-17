"""Model choice, readiness and preparation for the CLI and for setup.

Commands without a model or configuration keep the Timestral default of 0.6.
Preparing a model never changes forecasts, watches or the workspace default.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from .contracts import DomainError
from .model_licenses import record_acceptance
from .providers.configuration import DEFAULT_TIMESTRAL_MODEL, configured_providers
from .providers.models import LEGACY_MODEL, MODELS, NEW_WORKSPACE_MODEL, model_spec
from .workspace_config import load_workspace, workspace_model, write_workspace

READY_STATUSES = {"cached", "loaded"}


def provider_size(model_id: str, config: dict | None) -> str:
    """Timestral size behind an id: ``timestral`` follows the workspace's legacy size."""
    if model_id == "timestral_123m":
        return "123m"
    if model_id == LEGACY_MODEL and config is not None:
        return config.get("timestral_model", DEFAULT_TIMESTRAL_MODEL)
    return DEFAULT_TIMESTRAL_MODEL


def provider_for(model_id: str, config: dict | None = None):
    model_spec(model_id)  # unknown ids get the structured error with the valid list
    return configured_providers(provider_size(model_id, config))[model_id]


def target_model(
    model_id: str | None, config_path: Path | None, timestral_model: str | None
) -> tuple[str, dict | None]:
    """Resolve the model a command acts on, and the workspace it came from."""
    if model_id is not None:
        if config_path is not None:
            config = load_workspace(config_path)
            return model_id, config
        return model_id, None
    if config_path is not None:
        config = load_workspace(config_path)
        return workspace_model(config), config
    if timestral_model is not None:
        return ("timestral_123m" if timestral_model == "123m" else LEGACY_MODEL), None
    return LEGACY_MODEL, None


def model_row(
    model_id: str, default: str | None = None, config: dict | None = None
) -> dict:
    spec = model_spec(model_id)
    report = provider_for(model_id, config).check_model()
    return {
        "id": model_id,
        "label": report.get("label") or spec.label,
        "vendor": spec.vendor,
        "status": report["status"],
        "ready": report["status"] in READY_STATUSES,
        "weights_bytes": spec.weights_bytes,
        "license": spec.license_name,
        "commercial_use": spec.commercial_use,
        "default": model_id == default,
        "can_be_default": spec.can_be_default,
        "in_default_comparison": spec.in_default_comparison,
        "requires_acceptance": spec.requires_acceptance,
        "prepare_command": report["prepare_command"],
    }


def list_models(config_path: Path | None = None) -> dict:
    default = None
    config = None
    if config_path is not None:
        config = load_workspace(config_path)
        default = workspace_model(config)
    return {
        "default_model": default or LEGACY_MODEL,
        "models": [model_row(model_id, default, config) for model_id in MODELS],
    }


def status(
    model_id: str | None, config_path: Path | None, timestral_model: str | None
) -> dict:
    model_id, config = target_model(model_id, config_path, timestral_model)
    return provider_for(model_id, config).check_model()


def _ready_ids() -> set[str]:
    return {
        model_id
        for model_id in MODELS
        if provider_for(model_id).check_model()["status"] in READY_STATUSES
    }


def prepare_with_report(model_id: str, provider) -> dict:
    """Prepare one model and name the others that stopped being ready (§5.2, review-2 A2)."""
    before = _ready_ids()
    result = provider.prepare_model()
    result["others_no_longer_ready"] = sorted(before - _ready_ids() - {model_id})
    return result


def prepare(
    model_id: str | None,
    config_path: Path | None,
    timestral_model: str | None,
    accept_license: str | None = None,
) -> dict:
    model_id, config = target_model(model_id, config_path, timestral_model)
    spec = model_spec(model_id)
    provider = provider_for(model_id, config)
    if accept_license is not None:
        if (
            spec.requires_acceptance is None
            or accept_license != spec.requires_acceptance
        ):
            raise DomainError(
                "license_id_mismatch",
                {"model": model_id, "expected": spec.requires_acceptance},
            )
        record_acceptance(spec.requires_acceptance, spec.revision)
    return prepare_with_report(model_id, provider)


def use(model_id: str, config_path: Path) -> dict:
    """Make a prepared model the workspace default. Forecasts and watches are untouched."""
    spec = model_spec(model_id)
    if not spec.can_be_default:
        raise DomainError("model_not_default", {"model": model_id})
    config = load_workspace(config_path)
    report = provider_for(model_id, config).check_model()
    if report["status"] not in READY_STATUSES:
        raise DomainError(
            "model_not_prepared",
            {
                "provider": model_id,
                "status": report["status"],
                "prepare_command": report["prepare_command"],
            },
        )
    # timestral_model stays: it fixes the size behind the `timestral` ID.
    updated = {**config, "model": model_id}
    write_workspace(config_path, updated)
    return {
        "model": model_id,
        "previous": workspace_model(config),
        "restart_required": workspace_model(config) != model_id,
        "changed_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
    }


def print_result(result: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, sort_keys=True))
        return
    if "models" in result:
        print(f"default: {result['default_model']}")
        for row in result["models"]:
            marker = "*" if row["default"] else " "
            print(
                f"{marker} {row['id']:<16} {row['status']:<22} {row['license']} "
                f"(commercial use: {row['commercial_use']})"
            )
        return
    for key in sorted(result):
        print(f"{key}: {result[key]}")


def check_setup_model(
    config: dict, config_path: Path, model: str | None, timestral_model: str | None
) -> None:
    """An existing area keeps its model; switching is an explicit `model use`."""
    current = workspace_model(config)
    size_differs = timestral_model is not None and (
        current not in {LEGACY_MODEL, "timestral_123m"}
        or timestral_model != provider_size(current, config)
    )
    if (model is not None and model != current) or size_differs:
        wanted = model or (
            "timestral_123m" if timestral_model == "123m" else LEGACY_MODEL
        )
        raise DomainError(
            "workspace_model_conflict",
            {
                "model": current,
                "recovery": f"Run: forecast-anything model use {wanted} --config {config_path} to switch, or choose a new workspace.",
            },
        )


def new_workspace_model(model: str | None, timestral_model: str | None) -> str | None:
    """A new area defaults to Chronos-3 Small unless Timestral was chosen."""
    if model is not None:
        return model
    return None if timestral_model is not None else NEW_WORKSPACE_MODEL


def run_command(args) -> int:
    """Dispatch `forecast-anything model ...` and print the result."""
    if args.model_action == "list":
        result = list_models(args.config)
    elif args.model_action == "use":
        result = use(args.model, args.config)
    elif args.model_action == "prepare":
        result = prepare(
            args.model, args.config, args.timestral_model, args.accept_license
        )
    else:
        result = status(args.model, args.config, args.timestral_model)
    # status, prepare and use print JSON as in 0.6; list is text unless --json.
    print_result(result, args.model_action != "list" or args.json)
    if args.model_action in {"status", "prepare"}:
        return 0 if result["status"] in READY_STATUSES else 1
    return 0


def other_cached_models(default_id: str) -> list[dict]:
    """Other catalog models whose weights are cached, with the command that restores them."""
    rows = []
    for model_id in MODELS:
        if model_id == default_id:
            continue
        provider = provider_for(model_id)
        report = provider.check_model()
        present = getattr(provider, "weights_present", None)
        if present is not None:
            cached = present()
        else:
            cached = report["status"] in {"cached", "loaded"}
        if cached:
            rows.append({"id": model_id, "prepare_command": report["prepare_command"]})
    return sorted(rows, key=lambda row: row["id"])


def verify_default_model(runtime) -> None:
    """Load the workspace default model, whichever family it belongs to."""
    if runtime.required_provider is None:
        raise DomainError("required_model_unavailable", {"provider": None})
    runtime.providers[runtime.required_provider].verify_cached_model()


def _forecast_model(node) -> str:
    provider = node.config.get("provider")
    return provider if isinstance(provider, str) else ""


def attach_model_notes(report: dict, model_id: str, prepared: dict | None) -> None:
    """Name what an install broke and the other cached models, whatever the outcome."""
    report["others_no_longer_ready"] = (
        prepared["others_no_longer_ready"] if prepared else []
    )
    report["other_cached_models"] = other_cached_models(model_id)
