"""Licence acceptance is per user, per revision, owner-only, and fails closed."""

import json
import os
import stat

import pytest
from model_adapter_fixtures import fake_distribution, install_snapshot

from forecast_anything.contracts import DomainError
from forecast_anything.model_licenses import is_accepted, record_acceptance
from forecast_anything.providers.models import model_spec
from forecast_anything.providers.timesfm import TimesFM3Provider

LICENSE_ID = "timesfm-non-commercial-license-v1.0"


def test_acceptance_is_recorded_with_owner_only_permissions(tmp_path):
    path = tmp_path / "licenses.json"
    spec = model_spec("timesfm_3")
    record_acceptance(LICENSE_ID, spec.revision, path)
    assert is_accepted(LICENSE_ID, spec.revision, path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_acceptance_does_not_cover_another_revision(tmp_path):
    path = tmp_path / "licenses.json"
    record_acceptance(LICENSE_ID, "old-revision", path)
    assert not is_accepted(LICENSE_ID, "297aa8f81ab7e152fa70c00de64e2da596d50572", path)


@pytest.mark.parametrize("content", ["not json", "[]", '{"accepted": []}', "{}"])
def test_malformed_record_counts_as_not_accepted(tmp_path, content):
    path = tmp_path / "licenses.json"
    path.write_text(content)
    assert not is_accepted(LICENSE_ID, "anything", path)


def test_missing_record_is_not_accepted(tmp_path):
    assert not is_accepted(LICENSE_ID, "anything", tmp_path / "absent.json")


@pytest.fixture
def unaccepted(monkeypatch, tmp_path):
    monkeypatch.setenv("FORECAST_ANYTHING_MODEL_LICENSES", str(tmp_path / "none.json"))
    spec = model_spec("timesfm_3")
    install_snapshot(monkeypatch, tmp_path, spec.checkpoint, spec.revision)
    fake_distribution(monkeypatch, "timesfm", "3.0.2")
    return TimesFM3Provider(spec)


def test_prepare_stops_before_installing_or_downloading(unaccepted, monkeypatch):
    def must_not_run(*args, **kwargs):
        raise AssertionError("preparation must not install or download")

    monkeypatch.setattr(unaccepted, "prepare_dependencies", must_not_run)
    with pytest.raises(DomainError) as error:
        unaccepted.prepare_model()
    assert error.value.code == "license_not_accepted"
    assert error.value.details["license_url"].endswith("/LICENSE")
    assert "--accept-license " + LICENSE_ID in error.value.details["accept_with"]
    assert (
        "Non-commercial" in error.value.details["notice"]
        or "non-commercial" in error.value.details["notice"]
    )


def test_cached_weights_are_unusable_without_acceptance(unaccepted):
    report = unaccepted.check_model()
    assert report["status"] == "license_not_accepted"
    assert report["ready"] is False
    assert report["commercial_use"] == "not_allowed"
    with pytest.raises(DomainError, match="license_not_accepted"):
        unaccepted.verify_cached_model()


def test_acceptance_of_current_revision_unlocks_loading(
    unaccepted, tmp_path, monkeypatch
):
    spec = model_spec("timesfm_3")
    record_acceptance(LICENSE_ID, spec.revision, tmp_path / "none.json")
    monkeypatch.setenv("FORECAST_ANYTHING_MODEL_LICENSES", str(tmp_path / "none.json"))
    assert is_accepted(LICENSE_ID, spec.revision)
    assert unaccepted.check_model()["status"] != "license_not_accepted"


def test_license_is_not_accepted_implicitly_by_other_flags(tmp_path):
    path = tmp_path / "licenses.json"
    path.write_text(json.dumps({"version": 1, "accepted": {}}))
    assert not is_accepted(LICENSE_ID, "297aa8f81ab7e152fa70c00de64e2da596d50572", path)
