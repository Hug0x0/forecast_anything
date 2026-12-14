"""Catalog pins, licences and registration; the core must import without model packages."""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from forecast_anything.contracts import DomainError
from forecast_anything.providers import configuration
from forecast_anything.providers.configuration import configured_providers
from forecast_anything.providers.models import (
    LEGACY_MODEL,
    MODELS,
    NEW_WORKSPACE_MODEL,
    default_model_ids,
    model_spec,
    primary_provider_ids,
)

ROOT = Path(__file__).resolve().parents[2]


def test_pyproject_extras_match_the_catalog_pins():
    extras = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"][
        "optional-dependencies"
    ]
    chronos = model_spec("chronos_3_small")
    timesfm = model_spec("timesfm_3")
    assert f"{chronos.package}=={chronos.package_version}" in extras["chronos"]
    assert f"{timesfm.package}[torch]=={timesfm.package_version}" in extras["timesfm"]


def test_new_workspace_default_is_chronos_small_and_legacy_is_timestral():
    assert NEW_WORKSPACE_MODEL == "chronos_3_small"
    assert LEGACY_MODEL == "timestral"
    assert model_spec(NEW_WORKSPACE_MODEL).can_be_default


def test_catalog_revisions_and_digests_match_the_plan():
    pins = {
        "chronos_3_small": ("807c03969daac1d7048aa2af2b7dadcee11d4747", 311325628),
        "chronos_3_mini": ("5cb6b99d5bc3d8c2817dd54045e683835aba4746", 92882932),
        "timesfm_2_5": ("1d952420fba87f3c6dee4f240de0f1a0fbc790e3", 925181104),
        "timesfm_3": ("297aa8f81ab7e152fa70c00de64e2da596d50572", 1322898824),
    }
    for model_id, (revision, size) in pins.items():
        spec = model_spec(model_id)
        assert spec.revision == revision
        assert spec.weights_bytes == size
        assert len(spec.weights_sha256) == 64


def test_timesfm_3_is_restricted_to_accepted_non_commercial_use():
    spec = model_spec("timesfm_3")
    assert spec.commercial_use == "not_allowed"
    assert spec.requires_acceptance == "timesfm-non-commercial-license-v1.0"
    assert not spec.can_be_default
    assert not spec.in_default_comparison


def test_chronos_and_timesfm_2_5_are_apache_and_default_comparable():
    for model_id in ("chronos_3_small", "chronos_3_mini", "timesfm_2_5"):
        spec = model_spec(model_id)
        assert spec.license_id == "apache-2.0"
        assert spec.commercial_use == "allowed"
        assert spec.requires_acceptance is None
        assert spec.in_default_comparison


def test_timestral_pins_are_unchanged_and_still_importable_from_configuration():
    assert configuration.TIMESTRAL_MODELS == {
        "28m": (
            "mistralai/Timestral-28M",
            "49b26409ac87b5935539a5d8ffe7f397b720db47",
        ),
        "123m": (
            "mistralai/Timestral-123M",
            "5a147287addda85f6acd8da3fb8858fe9af7e8f7",
        ),
    }
    assert (
        configuration.TIMESTRAL_CODE_REVISION
        == "a534bdbd244d64f3d9d743f46c7bf6fc330ed4ff"
    )


def test_unknown_model_lists_valid_ids():
    with pytest.raises(DomainError, match="unknown_model") as error:
        model_spec("gpt")
    assert "chronos_3_small" in error.value.details["supported_models"]


def test_defaults_and_primary_ids_come_from_the_catalog():
    assert set(default_model_ids()) == {
        "chronos_3_small",
        "chronos_3_mini",
        "timesfm_2_5",
        "timestral",
        "timestral_123m",
    }
    assert primary_provider_ids() == frozenset(MODELS)


def test_every_registered_model_reports_its_own_key():
    providers = configured_providers()
    for model_id in MODELS:
        assert model_id in providers
        assert providers[model_id].capabilities().provider_id == model_id


def test_construction_loads_no_code_or_weights(monkeypatch):
    for name in ("torch", "chronos", "timesfm", "timesfm3", "timestral"):
        monkeypatch.setitem(sys.modules, name, None)
    providers = configured_providers()
    assert "chronos_3_small" in providers


def test_core_imports_without_torch_or_model_packages():
    script = """
import sys
class Block:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'torch', 'transformers', 'chronos', 'timesfm', 'timesfm3', 'timestral', 'huggingface_hub'}:
            raise AssertionError('optional model import: ' + fullname)
sys.meta_path.insert(0, Block())
from forecast_anything.providers.configuration import configured_providers
providers = configured_providers()
for name in ('chronos_3_small', 'timesfm_2_5', 'timesfm_3', 'timestral_123m'):
    providers[name].check_model()
"""
    subprocess.run([sys.executable, "-c", script], check=True)


def test_timestral_stays_in_the_default_comparison_but_timesfm_3_does_not():
    assert model_spec("timestral").in_default_comparison
    assert model_spec("timestral_123m").in_default_comparison
    assert not model_spec("timesfm_3").in_default_comparison
