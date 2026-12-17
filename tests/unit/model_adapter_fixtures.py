"""Fake model packages and cache snapshots for adapter tests; no weights, no network."""

import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from forecast_anything.contracts import ForecastRequest, Observation, Snapshot

T = datetime(2026, 10, 24, tzinfo=UTC)


def request(values=None, horizon=2, known=None):
    """Two series, 'a' with a gap and 'b' complete, hourly, ending at T."""
    values = values or {"b": (3.0, 4.0), "a": (1.0, None)}
    observations = tuple(
        Observation(
            series_id=series,
            event_time=T - timedelta(hours=len(vs) - 1 - i),
            available_at=T,
            revision="r",
            value=v,
            unit="kWh" if series == "b" else "count",
        )
        for series, vs in values.items()
        for i, v in enumerate(vs)
    )
    return ForecastRequest(
        snapshot=Snapshot(
            snapshot_id="fixture",
            as_of=T,
            observations=observations,
            assumptions=("fixture history",),
        ),
        horizon=horizon,
        frequency="1h",
        known_future=known,
    )


def install_snapshot(monkeypatch, tmp_path, checkpoint: str, revision: str) -> None:
    """Create the weight files a prepared cache would hold for this checkpoint."""
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    snapshot = (
        tmp_path / ("models--" + checkpoint.replace("/", "--")) / "snapshots" / revision
    )
    snapshot.mkdir(parents=True, exist_ok=True)
    (snapshot / "config.json").write_text("{}")
    (snapshot / "model.safetensors").write_bytes(b"fixture weights")


def fake_distribution(monkeypatch, module: str, version: str | None) -> None:
    """Pretend a package is installed at `version` (None means not installed)."""
    from importlib.metadata import PackageNotFoundError

    def distribution(name):
        if name != module or version is None:
            raise PackageNotFoundError(name)
        return SimpleNamespace(version=version)

    monkeypatch.setattr(
        "forecast_anything.providers.local_model.distribution", distribution
    )


def fake_torch(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(float32="float32"))
