"""Registering a named public series through the API yields a usable snapshot."""

from datetime import timedelta

from api_fixtures import T, setup

from forecast_anything.connectors import public
from forecast_anything.jobs import JobQueue
from forecast_anything.worker import Worker


def fake_npm(url):
    start, end = url.split("/range/")[1].split("/")[0].split(":")
    first = T.date().fromisoformat(start)
    count = (T.date().fromisoformat(end) - first).days + 1
    return {
        "downloads": [
            {"day": f"{first + timedelta(days=n)}", "downloads": 100 + n % 7}
            for n in range(count)
        ]
    }


def test_public_source_registers_previews_and_snapshots(tmp_path, monkeypatch):
    monkeypatch.setattr(public, "fetch_json", fake_npm)
    monkeypatch.setattr(public, "_today", lambda: T.date())
    ledger, runtime, client = setup(tmp_path)
    body = {
        "source_id": "react",
        "provider": "npm_downloads",
        "target": "react",
        "start": f"{T.date() - timedelta(days=60)}",
    }
    preview = client.post("/v1/sources/public-preview", json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()["unresolved"] == []

    registration = client.post("/v1/sources/public", json=body)
    assert registration.status_code == 201, registration.text
    assert registration.json()["kind"] == "public"
    assert registration.json()["refresh_seconds"] == 86400
    configuration = client.get("/v1/sources/react/configuration").json()
    assert configuration["mapping"]["available_at"]["delay"] == "2d"

    Worker(runtime, JobQueue(ledger)).run_due(T)
    job = client.get(f"/v1/jobs/{registration.json()['job_id']}").json()
    assert job["state"] == "completed", job
    candidate = client.get("/v1/candidates/" + job["result"]["candidate_ids"][0])
    epoch = ledger.get_discovery_epoch(candidate.json()["epoch_id"])
    snapshot = ledger.get_snapshot(epoch.source_snapshot_ids[0])
    # Sixty days up to yesterday, minus yesterday itself (usable tomorrow).
    assert len(snapshot.observations) == 59
    assert snapshot.observations[-1].available_at == T.replace(hour=0)


def test_invalid_public_targets_are_rejected_before_any_fetch(tmp_path, monkeypatch):
    monkeypatch.setattr(
        public, "fetch_json", lambda url: (_ for _ in ()).throw(AssertionError(url))
    )
    _, _, client = setup(tmp_path)
    response = client.post(
        "/v1/sources/public",
        json={"source_id": "x", "provider": "npm_downloads", "target": "../x"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_public_target"
    unknown = client.post(
        "/v1/sources/public",
        json={"source_id": "x", "provider": "github_stars", "target": "a/b"},
    )
    assert unknown.status_code == 422


def test_unique_devices_preview_uses_a_language_code_and_daily_counts(
    tmp_path, monkeypatch
):
    def fetch(url):
        assert "/unique-devices/it.wikipedia.org/all-sites/daily/" in url
        return {"items": [{"timestamp": "20261020", "devices": 17}]}

    monkeypatch.setattr(public, "fetch_json", fetch)
    monkeypatch.setattr(public, "_today", lambda: T.date())
    _, _, client = setup(tmp_path)
    body = {"source_id": "wiki", "provider": "unique_devices", "target": "it"}
    preview = client.post("/v1/sources/public-preview", json=body)
    assert preview.status_code == 200, preview.text
    profile = preview.json()
    assert profile["sample_rows"] == [{"date": "2026-10-20", "value": 17}]
    assert profile["proposed_mapping"]["unit"] == {"constant": "devices"}
    assert any("one reader" in note for note in profile["assumptions"])
