"""What `model prepare` asks the package installer for."""

import os
from importlib.resources import files

import pytest

from forecast_anything.providers import local_model, timestral
from forecast_anything.providers.configuration import configured_providers


def _install_environment(monkeypatch, platform, **variables):
    for name in ("UV_TORCH_BACKEND", "PIP_EXTRA_INDEX_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(local_model.sys, "platform", platform)
    calls = []
    monkeypatch.setattr(
        local_model.subprocess, "run", lambda command, **options: calls.append(options)
    )
    configured_providers()["timestral"]._install_model_dependency()
    [options] = calls
    return options["env"]


def test_linux_installs_the_cpu_build_of_torch(monkeypatch):
    environment = _install_environment(monkeypatch, "linux")

    assert environment["UV_TORCH_BACKEND"] == "cpu"
    assert environment["PIP_EXTRA_INDEX_URL"] == timestral.CPU_TORCH_INDEX
    assert environment["PATH"] == os.environ["PATH"]


def test_a_chosen_torch_build_is_kept(monkeypatch):
    environment = _install_environment(monkeypatch, "linux", UV_TORCH_BACKEND="auto")

    assert environment["UV_TORCH_BACKEND"] == "auto"


def test_macos_installs_torch_from_pypi(monkeypatch):
    environment = _install_environment(monkeypatch, "darwin")

    assert not {"UV_TORCH_BACKEND", "PIP_EXTRA_INDEX_URL"} & set(environment)


@pytest.mark.parametrize("zone", ["UTC", "Europe/Rome"])
def test_time_zones_do_not_depend_on_the_system(zone):
    """Minimal Linux images have no /usr/share/zoneinfo."""
    assert files("tzdata").joinpath("zoneinfo", *zone.split("/")).is_file()
