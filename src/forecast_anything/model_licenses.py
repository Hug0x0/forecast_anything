"""Per-user record of accepted model licences, kept private and fail-closed.

A licence accepted for one revision does not cover a later revision. Unreadable
or malformed records count as not accepted. Nothing here calls the network.
"""

import json
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

from .contracts import DomainError

LICENSE_FILE_ENV = "FORECAST_ANYTHING_MODEL_LICENSES"
FILE_NAME = "model-licenses.json"


def user_data_dir() -> Path:
    import sys

    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Forecast Anything"
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(base).expanduser() / "forecast-anything"


def license_path() -> Path:
    override = os.environ.get(LICENSE_FILE_ENV)
    return Path(override).expanduser() if override else user_data_dir() / FILE_NAME


def _read(path: Path) -> dict:
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 65536:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return {}
    accepted = data.get("accepted") if isinstance(data, dict) else None
    return accepted if isinstance(accepted, dict) else {}


def is_accepted(license_id: str, revision: str, path: Path | None = None) -> bool:
    record = _read(path or license_path()).get(license_id)
    return isinstance(record, dict) and record.get("revision") == revision


def accepted_at(license_id: str, path: Path | None = None) -> str | None:
    record = _read(path or license_path()).get(license_id)
    return record.get("accepted_at") if isinstance(record, dict) else None


def record_acceptance(license_id: str, revision: str, path: Path | None = None) -> dict:
    """Write the acceptance atomically with owner-only permissions."""
    path = path or license_path()
    accepted = _read(path)
    entry = {
        "revision": revision,
        "accepted_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
    }
    accepted[license_id] = entry
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "accepted": accepted}, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise DomainError("model_license_record_failed", {}) from error
    return entry
