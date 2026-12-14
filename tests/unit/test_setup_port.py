"""Setup never leaves a workspace on a port it cannot use."""

import json
import socket
from contextlib import ExitStack

import pytest

from forecast_anything import local_services, setup_local
from forecast_anything.contracts import DomainError
from forecast_anything.local_services import worker_lock
from forecast_anything.workspace_config import load_workspace


class Service:
    def run(self, action):
        pass

    def inspect(self):
        return {
            "ready": True,
            "authentication": "accepted",
            "runtime_version": "1",
            "client_version": "1",
            "recovery": [],
        }


class Model:
    def verify_cached_model(self):
        pass


def listen(port=0):
    listener = socket.socket()
    listener.bind(("127.0.0.1", port))
    listener.listen()
    return listener


@pytest.fixture
def busy():
    with listen() as listener:
        yield listener.getsockname()[1]


@pytest.fixture
def free():
    with listen() as listener:
        port = listener.getsockname()[1]
    return port


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_local.sys, "platform", "darwin")
    monkeypatch.setattr(setup_local, "find_spec", lambda name: object())
    monkeypatch.setattr(
        setup_local, "configured_providers", lambda model: {"timestral": Model()}
    )
    monkeypatch.setattr(setup_local, "user_service", lambda cfg, exe: Service())
    monkeypatch.setattr(setup_local, "_client_lock", lambda c: tmp_path / "c.lock")

    def run(port=None):
        setup_local.setup(
            tmp_path / "ws",
            None,
            port,
            None,
            None,
            False,
            tmp_path / "bin",
            # Timestral is chosen explicitly: a new area now defaults to Chronos-3 Small.
            timestral_model="28m",
            client="none",
        )
        return load_workspace(tmp_path / "ws" / "config.json")

    return run


def test_a_busy_default_port_is_skipped(setup, monkeypatch):
    with ExitStack() as stack:
        first = stack.enter_context(listen()).getsockname()[1]
        monkeypatch.setattr(local_services, "DEFAULT_PORT", first)

        assert first < setup()["port"] < first + local_services.PORT_CANDIDATES


def test_a_busy_requested_port_creates_no_workspace(setup, tmp_path, busy, free):
    with pytest.raises(DomainError) as error:
        setup(busy)

    assert error.value.code == "port_in_use"
    assert not (tmp_path / "ws" / "config.json").exists()
    assert setup(free)["port"] == free


def test_a_stopped_workspace_moves_to_the_requested_port(setup, tmp_path, free):
    before = setup()
    config = tmp_path / "ws" / "config.json"

    after = setup(free)

    assert after == {**before, "port": free}
    assert config.stat().st_mode & 0o777 == 0o600
    assert json.loads(config.read_text())["token"] == before["token"]


def test_a_stopped_workspace_never_moves_to_a_busy_port(setup, busy):
    before = setup()

    with pytest.raises(DomainError) as error:
        setup(busy)

    assert error.value.code == "port_in_use"
    assert setup() == before


def test_a_running_workspace_keeps_its_port(setup, tmp_path, free):
    before = setup()

    with (
        worker_lock(tmp_path / "ws" / "state.db"),
        pytest.raises(DomainError) as error,
    ):
        setup(free)

    assert error.value.code == "workspace_port_conflict"
    assert error.value.details["port"] == before["port"]
    assert setup() == before
