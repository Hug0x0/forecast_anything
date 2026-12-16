"""Pinned model catalog: plain data, with no torch or model-package imports.

Revisions and digests mirror integrations/models.lock.json. Timestral keeps its
original pins, because existing outputs and provenance depend on them. Importing
this module is free: nothing here loads code, weights or the network.
"""

from dataclasses import dataclass

from ..contracts import DomainError

TIMESTRAL_CHECKPOINT = "mistralai/Timestral-28M"
TIMESTRAL_REVISION = "49b26409ac87b5935539a5d8ffe7f397b720db47"
TIMESTRAL_CODE_REVISION = "a534bdbd244d64f3d9d743f46c7bf6fc330ed4ff"
TIMESTRAL_123M_CHECKPOINT = "mistralai/Timestral-123M"
TIMESTRAL_123M_REVISION = "5a147287addda85f6acd8da3fb8858fe9af7e8f7"

TIMESTRAL_LICENSE_SUMMARY = (
    "Modified MIT; global consolidated monthly revenue above USD 20 million "
    "requires a separate license"
)
TIMESTRAL_LICENSE_ID = "timestral-modified-mit"
TIMESFM_NON_COMMERCIAL_LICENSE_ID = "timesfm-non-commercial-license-v1.0"
TIMESFM_NON_COMMERCIAL_NOTICE = (
    "TimesFM 3 is for non-commercial use only. Do not use its forecasts for "
    "business decisions, client work or production systems. Each user accepts "
    "Google's licence for themselves."
)

NEW_WORKSPACE_MODEL = "chronos_3_small"
LEGACY_MODEL = "timestral"


@dataclass(frozen=True)
class ModelSpec:
    provider_id: str
    label: str
    vendor: str
    family: str  # "timestral", "chronos3", "timesfm2_5" or "timesfm3"
    checkpoint: str
    revision: str
    package: str | None  # PyPI distribution; None for Timestral (git pin)
    package_version: str | None
    code_revision: str  # Timestral git commit; "<package>==<version>" otherwise
    weights_sha256: str | None
    weights_bytes: int | None
    license_id: str
    license_name: str
    license_summary: str
    commercial_use: str  # "allowed", "restricted" or "not_allowed"
    requires_acceptance: str | None
    can_be_default: bool
    in_default_comparison: bool
    supports_known_future: bool

    @property
    def license_url(self) -> str:
        return f"https://huggingface.co/{self.checkpoint}/blob/{self.revision}/LICENSE"

    @property
    def prepare_command(self) -> str:
        return f"forecast-anything model prepare {self.provider_id}"


def _timestral(
    size: str, checkpoint: str, revision: str, provider_id: str
) -> ModelSpec:
    return ModelSpec(
        provider_id=provider_id,
        label=f"Timestral {size}",
        vendor="Mistral AI",
        family="timestral",
        checkpoint=checkpoint,
        revision=revision,
        package=None,
        package_version=None,
        code_revision=TIMESTRAL_CODE_REVISION,
        weights_sha256=None,
        weights_bytes=None,
        license_id=TIMESTRAL_LICENSE_ID,
        license_name="Modified MIT",
        license_summary=TIMESTRAL_LICENSE_SUMMARY,
        commercial_use="restricted",
        requires_acceptance=None,
        can_be_default=True,
        in_default_comparison=True,
        supports_known_future=True,
    )


_CHRONOS_PACKAGE = ("chronos-forecasting", "3.0.0")
_TIMESFM_PACKAGE = ("timesfm", "3.0.2")
_APACHE = dict(license_id="apache-2.0", license_name="Apache-2.0")


def _chronos(
    provider_id: str,
    label: str,
    checkpoint: str,
    revision: str,
    sha: str,
    size: int,
    *,
    default: bool,
) -> ModelSpec:
    package, version = _CHRONOS_PACKAGE
    return ModelSpec(
        provider_id=provider_id,
        label=label,
        vendor="Amazon",
        family="chronos3",
        checkpoint=checkpoint,
        revision=revision,
        package=package,
        package_version=version,
        code_revision=f"{package}=={version}",
        weights_sha256=sha,
        weights_bytes=size,
        license_summary="Apache License 2.0; commercial use allowed",
        commercial_use="allowed",
        requires_acceptance=None,
        can_be_default=default,
        in_default_comparison=True,
        supports_known_future=False,
        **_APACHE,
    )


MODELS: dict[str, ModelSpec] = {
    "chronos_3_small": _chronos(
        "chronos_3_small",
        "Chronos-3 Small",
        "amazon/chronos-3-small",
        "807c03969daac1d7048aa2af2b7dadcee11d4747",
        "db823149c223b1c164acac77a93ad1878589a5ba95d89d74ca56c6f2e97dd6d4",
        311325628,
        default=True,
    ),
    "chronos_3_mini": _chronos(
        "chronos_3_mini",
        "Chronos-3 Mini",
        "amazon/chronos-3-mini",
        "5cb6b99d5bc3d8c2817dd54045e683835aba4746",
        "dc42c2b3f18cfac3838af76fc325a54a88ddf44b170268a80f719b133504ca4c",
        92882932,
        default=True,
    ),
    "timesfm_2_5": ModelSpec(
        provider_id="timesfm_2_5",
        label="TimesFM 2.5",
        vendor="Google",
        family="timesfm2_5",
        checkpoint="google/timesfm-2.5-200m-pytorch",
        revision="1d952420fba87f3c6dee4f240de0f1a0fbc790e3",
        package=_TIMESFM_PACKAGE[0],
        package_version=_TIMESFM_PACKAGE[1],
        code_revision=f"{_TIMESFM_PACKAGE[0]}=={_TIMESFM_PACKAGE[1]}",
        weights_sha256="2f776efe6245e42b24bc4153ffdf61810140210e4bd3b01fb21f7aa779ab6ce8",
        weights_bytes=925181104,
        license_summary="Apache License 2.0; commercial use allowed",
        commercial_use="allowed",
        requires_acceptance=None,
        can_be_default=True,
        in_default_comparison=True,
        supports_known_future=False,
        **_APACHE,
    ),
    "timesfm_3": ModelSpec(
        provider_id="timesfm_3",
        label="TimesFM 3",
        vendor="Google",
        family="timesfm3",
        checkpoint="google/timesfm-3.0-pytorch",
        revision="297aa8f81ab7e152fa70c00de64e2da596d50572",
        package=_TIMESFM_PACKAGE[0],
        package_version=_TIMESFM_PACKAGE[1],
        code_revision=f"{_TIMESFM_PACKAGE[0]}=={_TIMESFM_PACKAGE[1]}",
        weights_sha256="a7592b0a8432baee54483254e5647856911ce69e09d09a9bb65904b2d98f17da",
        weights_bytes=1322898824,
        license_id=TIMESFM_NON_COMMERCIAL_LICENSE_ID,
        license_name="TimesFM Non-Commercial License v1.0",
        license_summary="Non-commercial use only",
        commercial_use="not_allowed",
        requires_acceptance=TIMESFM_NON_COMMERCIAL_LICENSE_ID,
        can_be_default=False,
        in_default_comparison=False,
        supports_known_future=False,
    ),
    "timestral": _timestral(
        "28M", TIMESTRAL_CHECKPOINT, TIMESTRAL_REVISION, "timestral"
    ),
    "timestral_123m": _timestral(
        "123M", TIMESTRAL_123M_CHECKPOINT, TIMESTRAL_123M_REVISION, "timestral_123m"
    ),
}


def model_spec(model_id: str) -> ModelSpec:
    try:
        return MODELS[model_id]
    except KeyError:
        raise DomainError(
            "unknown_model", {"model": model_id, "supported_models": sorted(MODELS)}
        ) from None


def primary_provider_ids() -> frozenset[str]:
    """Every catalog model may be a primary forecaster; defaults are narrower."""
    return frozenset(MODELS)


def default_model_ids() -> tuple[str, ...]:
    return tuple(name for name, spec in MODELS.items() if spec.can_be_default)
