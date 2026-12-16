"""Pinned product providers. Construction never loads model code or weights.

Pins live in models.py, which also keeps the Timestral constants importable here.
The seasonal provider is retained for explicitly declared comparisons.
"""

import os
from typing import Any

from ..contracts import DomainError
from .base import ForecastProvider
from .baseline import SeasonalNaiveProvider
from .chronos import Chronos3Provider
from .classical import AutoARIMAProvider, ETSProvider, ThetaProvider
from .ensemble import EnsembleProvider
from .models import (
    LEGACY_MODEL,
    MODELS,
    NEW_WORKSPACE_MODEL,
    TIMESTRAL_123M_CHECKPOINT,
    TIMESTRAL_123M_REVISION,
    TIMESTRAL_CHECKPOINT,
    TIMESTRAL_CODE_REVISION,
    TIMESTRAL_REVISION,
    model_spec,
    primary_provider_ids,
)
from .pipeline import ForecastPipelineProvider
from .timesfm import TimesFM3Provider, TimesFM25Provider
from .timestral import TimestralProvider

__all__ = [
    "DEFAULT_TIMESTRAL_MODEL",
    "LEGACY_MODEL",
    "MODELS",
    "NEW_WORKSPACE_MODEL",
    "TIMESTRAL_CHECKPOINT",
    "TIMESTRAL_CODE_REVISION",
    "TIMESTRAL_MODELS",
    "TIMESTRAL_MODEL_ENV",
    "TIMESTRAL_REVISION",
    "configured_providers",
    "pinned_timestral_provider",
    "primary_provider_ids",
]

DEFAULT_TIMESTRAL_MODEL = "28m"
TIMESTRAL_MODEL_ENV = "FORECAST_ANYTHING_TIMESTRAL_MODEL"
TIMESTRAL_MODELS = {
    "28m": (TIMESTRAL_CHECKPOINT, TIMESTRAL_REVISION),
    "123m": (TIMESTRAL_123M_CHECKPOINT, TIMESTRAL_123M_REVISION),
}


def pinned_timestral_provider(
    model: str = DEFAULT_TIMESTRAL_MODEL,
    *,
    provider_id: str = "timestral",
) -> TimestralProvider:
    if model not in TIMESTRAL_MODELS:
        raise DomainError(
            "invalid_provider_configuration",
            {
                "variable": TIMESTRAL_MODEL_ENV,
                "supported_models": list(TIMESTRAL_MODELS),
            },
        )
    checkpoint, revision = TIMESTRAL_MODELS[model]
    if provider_id != "timestral":
        prepare_command = model_spec(provider_id).prepare_command
    else:
        prepare_command = "forecast-anything model prepare"
        if model != DEFAULT_TIMESTRAL_MODEL:
            prepare_command += f" --timestral-model {model}"
    spec = model_spec("timestral_123m" if model == "123m" else "timestral")
    return TimestralProvider(
        checkpoint,
        revision,
        TIMESTRAL_CODE_REVISION,
        prepare_command=prepare_command,
        provider_id=provider_id,
        spec=spec,
    )


def catalog_providers() -> dict[str, Any]:
    """Model adapters from the catalog; constructing one loads nothing."""
    return {
        "timestral": pinned_timestral_provider("28m"),
        "chronos_3_small": Chronos3Provider(model_spec("chronos_3_small")),
        "chronos_3_mini": Chronos3Provider(model_spec("chronos_3_mini")),
        "timesfm_2_5": TimesFM25Provider(model_spec("timesfm_2_5")),
        "timesfm_3": TimesFM3Provider(model_spec("timesfm_3")),
        "timestral_123m": pinned_timestral_provider(
            "123m", provider_id="timestral_123m"
        ),
    }


def configured_providers(model: str | None = None) -> dict[str, Any]:
    """Register every catalog model and reject conflicting legacy pins.

    Every value is a ForecastProvider. Nothing is prepared, loaded or downloaded
    here; a model is checked only when it is used or prepared.
    """
    provider = pinned_timestral_provider(
        os.environ.get(TIMESTRAL_MODEL_ENV, DEFAULT_TIMESTRAL_MODEL)
        if model is None
        else model
    )
    expected = {
        "ENABLED": "1",
        "CHECKPOINT": provider.checkpoint,
        "REVISION": provider.revision,
        "CODE_REVISION": TIMESTRAL_CODE_REVISION,
    }
    for suffix, value in expected.items():
        name = f"FORECAST_ANYTHING_TIMESTRAL_{suffix}"
        if name in os.environ and os.environ[name].strip() != value:
            raise DomainError(
                "invalid_provider_configuration",
                {"variable": name, "expected": value, "required_provider": "timestral"},
            )
    statistical: dict[str, ForecastProvider] = {
        "seasonal_naive": SeasonalNaiveProvider(1),
        "ets": ETSProvider(),
        "theta": ThetaProvider(),
        "autoarima": AutoARIMAProvider(),
    }
    members: dict[str, ForecastProvider] = {
        **statistical,
        "timestral_28m": pinned_timestral_provider("28m"),
        "timestral_123m": pinned_timestral_provider("123m"),
    }
    return {
        **statistical,
        **catalog_providers(),
        # The workspace default replaces the catalog's 28M entry when sized 123M.
        "timestral": provider,
        "ensemble": EnsembleProvider(members, default_members=tuple(statistical)),
        "pipeline": ForecastPipelineProvider(members),
    }
