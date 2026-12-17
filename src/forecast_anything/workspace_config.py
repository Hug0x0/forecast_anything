"""Private configuration for a local workspace and its MCP client."""

import contextlib
import json
import os
import secrets
import sqlite3
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from .contracts import DomainError
from .local_services import available_port, worker_lock
from .providers.configuration import (
    DEFAULT_TIMESTRAL_MODEL,
    TIMESTRAL_MODEL_ENV,
    TIMESTRAL_MODELS,
)
from .providers.models import LEGACY_MODEL, MODELS
from .sources.catalog import SourceCatalog
from .store import Ledger


def _defaultable(model: str) -> bool:
    return model in MODELS and MODELS[model].can_be_default


def workspace_model(config: dict) -> str:
    """The workspace's default forecasting model; areas without a key keep Timestral."""
    return config.get("model", LEGACY_MODEL)


def default_model_from_environment() -> str:
    """FORECAST_ANYTHING_MODEL, checked like config.json: unset means Timestral."""
    value = os.environ.get("FORECAST_ANYTHING_MODEL")
    if value is None:
        return LEGACY_MODEL
    if not _defaultable(value):
        raise DomainError("invalid_workspace_model", {"model": value})
    return value


def create_workspace(
    directory: Path,
    csv_root: Path,
    port: int,
    *,
    timestral_model: str | None = None,
    model: str | None = None,
) -> Path:
    root = csv_root.resolve(strict=True)
    if not root.is_dir() or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("invalid workspace configuration")
    if timestral_model is not None and timestral_model not in TIMESTRAL_MODELS:
        raise ValueError("invalid Timestral model")
    if model is not None and timestral_model is not None:
        raise ValueError("choose either model or timestral_model")
    if model is not None and not _defaultable(model):
        raise ValueError("invalid workspace model")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = directory.resolve(strict=True)
    path = directory / "config.json"
    config = {
        "version": 1,
        "db": str(directory / "state.db"),
        "port": port,
        "token": secrets.token_urlsafe(32),
        "csv_roots": [str(root)],
        "source_ids": [],
    }
    if model is not None:
        config["model"] = model
    elif timestral_model is not None:
        config["timestral_model"] = timestral_model
    # Only Timestral areas bind a checkpoint in the ledger; catalog IDs carry their own.
    binds_timestral = model in (None, "timestral")
    timestral_size = (
        "123m"
        if model == "timestral_123m" or timestral_model == "123m"
        else DEFAULT_TIMESTRAL_MODEL
    )
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            if binds_timestral:
                checkpoint, _ = TIMESTRAL_MODELS[timestral_size]
                Ledger(Path(config["db"])).bind_forecast_checkpoint(checkpoint)
            json.dump(config, file, indent=2)
            file.write("\n")
    except (DomainError, OSError, sqlite3.Error):
        path.unlink(missing_ok=True)
        raise
    return path


def move_workspace_port(path: Path, port: int) -> None:
    """Give a workspace that is not running another free port."""
    config = load_workspace(path)
    try:
        with worker_lock(Path(config["db"])):
            available_port("127.0.0.1", port)
            _replace_config(path, {**config, "port": port})
    except DomainError as error:
        if error.code != "worker_already_running":
            raise
        raise DomainError(
            "workspace_port_conflict",
            {
                "port": config["port"],
                "recovery": "This workspace is running on its current port. Rerun setup without --port, or stop the service first.",
            },
        ) from None


def _replace_config(path: Path, config: dict) -> None:
    """Swap the whole file, so that a reader never sees a partial one."""
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(config, file, indent=2)
            file.write("\n")
        temporary.replace(path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def load_workspace(path: Path) -> dict:
    try:
        if path.stat().st_size > 65536:
            raise ValueError
        config = json.loads(path.read_text(encoding="utf-8"))
        optional = {"timestral_model", "model"}
        if not isinstance(config, dict) or set(config) - optional != {
            "version",
            "db",
            "port",
            "token",
            "csv_roots",
            "source_ids",
        }:
            raise ValueError
        if "model" in config and not _defaultable(config["model"]):
            raise ValueError
        if (
            config.get("timestral_model", DEFAULT_TIMESTRAL_MODEL)
            not in TIMESTRAL_MODELS
        ):
            raise ValueError
        if type(config["version"]) is not int or config["version"] != 1:
            raise ValueError
        if type(config["port"]) is not int or not 1 <= config["port"] <= 65535:
            raise ValueError
        if not isinstance(config["db"], str) or not Path(config["db"]).is_absolute():
            raise ValueError
        token = config["token"]
        if (
            not isinstance(token, str)
            or not token
            or any(not 33 <= ord(c) <= 126 for c in token)
        ):
            raise ValueError
        roots, ids = config["csv_roots"], config["source_ids"]
        if not isinstance(roots, list) or any(
            not isinstance(root, str)
            or not Path(root).is_absolute()
            or not Path(root).is_dir()
            for root in roots
        ):
            raise ValueError
        if not isinstance(ids, list) or any(
            not isinstance(item, str) or not item.strip() for item in ids
        ):
            raise ValueError
        return config
    except (ValueError, TypeError, OSError, UnicodeError):
        raise ValueError("invalid workspace configuration") from None


def apply_workspace(config: dict) -> None:
    os.environ.update(
        {
            TIMESTRAL_MODEL_ENV: config.get("timestral_model", DEFAULT_TIMESTRAL_MODEL),
            "FORECAST_ANYTHING_MODEL": workspace_model(config),
            "FORECAST_ANYTHING_WORKSPACE_TOKEN": config["token"],
            "FORECAST_ANYTHING_MCP_API_URL": f"http://127.0.0.1:{config['port']}",
            "FORECAST_ANYTHING_MCP_CSV_ROOTS": json.dumps(config["csv_roots"]),
            "FORECAST_ANYTHING_MCP_SOURCE_IDS": json.dumps(config["source_ids"]),
        }
    )


def manage_source_permissions(
    path: Path, action: str, source_id: str | None = None
) -> dict:
    """List or change MCP source grants in a private workspace config."""
    config = load_workspace(path)
    allowed = set(config["source_ids"])
    if action == "list":
        if source_id is not None:
            raise ValueError("source_id is only valid with grant or revoke")
        return {"source_ids": sorted(allowed), "restart_required": False}
    if action not in {"grant", "revoke"}:
        raise ValueError("unknown permission action")
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("source_id is required")
    source_id = source_id.strip()

    if action == "grant":
        database = Path(config["db"])
        if not database.is_file():
            raise ValueError("source_not_registered")
        try:
            SourceCatalog(database).get(source_id)
        except DomainError as error:
            if error.code == "source_not_found":
                raise ValueError("source_not_registered") from None
            raise ValueError("workspace database unavailable") from None
        except (OSError, sqlite3.Error, ValueError):
            raise ValueError("workspace database unavailable") from None

    previous = source_id in allowed
    if action == "grant":
        allowed.add(source_id)
    else:
        allowed.discard(source_id)

    changed = allowed != set(config["source_ids"])
    if changed:
        config["source_ids"] = sorted(allowed)
        write_workspace(path, config)
    result = {"action": action, "source_id": source_id}
    if action == "grant":
        result["state"] = "granted" if changed else "already_granted"
    else:
        result["state"] = "revoked" if previous else "not_granted"
    result["restart_required"] = changed
    return result


def write_workspace(path: Path, config: dict) -> None:
    """Atomically replace the private config without printing its contents."""
    path = Path(path)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(config, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()
        raise


def check_api(config: dict) -> dict:
    """Check authenticated API access and its shared-database worker heartbeat."""
    connection = HTTPConnection("127.0.0.1", config["port"], timeout=2)
    try:
        connection.request(
            "GET", "/v1/sources", headers={"Authorization": "Bearer " + config["token"]}
        )
        response = connection.getresponse()
        state = "available" if response.status == 200 else "authentication_or_api_error"
    except (OSError, HTTPException):
        state = "unreachable"
    finally:
        connection.close()

    worker = "unknown"
    if state == "available":
        health = HTTPConnection("127.0.0.1", config["port"], timeout=2)
        try:
            health.request("GET", "/health")
            response = health.getresponse()
            body = response.read(4097)
            if response.status == 200 and len(body) <= 4096:
                payload = json.loads(body)
                if isinstance(payload, dict) and payload.get("worker") in {
                    "running",
                    "stale",
                    "not_running",
                }:
                    worker = payload["worker"]
        except (OSError, HTTPException, ValueError, UnicodeError):
            pass
        finally:
            health.close()
    return {"api": state, "worker": worker}
