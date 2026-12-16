"""Lifecycle and forecast contract shared by pinned local model adapters.

Importing this module never imports torch or a model package. Subclasses supply
the package check, the loader and the inference; status, preparation, weight
verification, lazy loading, release and output validation live here.
"""

import gc
import hashlib
import os
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np

from ..contracts import Capabilities, DomainError, ForecastRequest
from ..model_licenses import is_accepted
from .forecast_contract import ForecastContract
from .models import TIMESFM_NON_COMMERCIAL_NOTICE, ModelSpec

CPU_TORCH_INDEX = "https://download.pytorch.org/whl/cpu"
WEIGHT_FILES = ("config.json", "model.safetensors")


def pinned_package_status(package: str, version: str) -> str | None:
    """None when the installed distribution is exactly the pinned version."""
    try:
        installed = distribution(package).version
    except PackageNotFoundError:
        return "missing_dependency"
    return None if installed == version else "code_revision_mismatch"


class LocalModelProvider(ForecastContract):
    """One pinned checkpoint per provider, loaded lazily and released on demand."""

    supports_known_future = False

    def __init__(
        self,
        *,
        provider_id: str,
        checkpoint: str,
        revision: str,
        code_revision: str,
        prepare_command: str,
        label: str,
        assumptions_note: str,
        spec: ModelSpec | None = None,
        inference_config: str = "",
    ):
        if not all(
            isinstance(v, str) and v.strip()
            for v in (checkpoint, revision, code_revision, provider_id)
        ):
            raise DomainError("invalid_model_provenance", {})
        self._provider_id = provider_id
        self._checkpoint = checkpoint
        self._revision = revision
        self._code_revision = code_revision
        self._prepare_command = prepare_command
        self._label = label
        self._assumptions_note = assumptions_note
        self._spec = spec
        self._inference_config = inference_config
        self._forecaster: Any = None
        self._load_lock = Lock()

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def checkpoint(self) -> str:
        return self._checkpoint

    @property
    def revision(self) -> str:
        return self._revision

    @property
    def code_revision(self) -> str:
        return self._code_revision

    def provider_revision(self) -> str:
        return (
            f"{self._checkpoint}@{self._revision};code={self._code_revision}"
            f"{self._inference_config}"
        )

    def capabilities(self) -> Capabilities:
        return Capabilities(
            provider_id=self._provider_id,
            provider_revision=self.provider_revision(),
            representations=("point", "marginal_quantiles"),
            supports_known_future=self.supports_known_future,
        )

    # Hooks implemented by subclasses.

    def _dependency_status(self) -> str | None:
        raise NotImplementedError

    def _install_requirement(self) -> str:
        raise NotImplementedError

    def _load_model(self) -> Any:
        raise NotImplementedError

    def _infer(
        self, rows: np.ndarray, horizon: int, known: np.ndarray | None
    ) -> tuple[np.ndarray, tuple[float, ...]]:
        """Return quantiles shaped (series, horizon, levels) and their levels."""
        raise NotImplementedError

    def _known_covariates(
        self, request: ForecastRequest, calendar: tuple, future: tuple
    ) -> tuple[np.ndarray | None, tuple[str, ...]]:
        if request.known_future is not None:
            raise DomainError(
                "unsupported_known_future", {"provider_id": self._provider_id}
            )
        return None, ()

    # Status and preparation.

    def _snapshot_path(self) -> Path:
        # Mirror the Hub's cache environment without importing its networking client.
        home = Path(
            os.environ.get(
                "HF_HOME",
                str(
                    Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
                    / "huggingface"
                ),
            )
        )
        cache = Path(
            os.environ.get(
                "HF_HUB_CACHE",
                os.environ.get("HUGGINGFACE_HUB_CACHE", str(home / "hub")),
            )
        ).expanduser()
        return (
            cache
            / ("models--" + self._checkpoint.replace("/", "--"))
            / "snapshots"
            / self._revision
        )

    def weights_present(self) -> bool:
        """Weight files are in the cache, whatever the code state (review-2 A1)."""
        return self._weights_cached()

    def _weights_cached(self) -> bool:
        path = self._snapshot_path()
        try:
            return all(
                (path / name).is_file() and (path / name).stat().st_size > 0
                for name in WEIGHT_FILES
            )
        except OSError:
            return False

    def check_model(self) -> dict:
        """Inspect installed provenance and exact cache revision, without network I/O.

        ``cached`` is artifact availability, not a successful in-process model load.
        Only explicit preparation or actual inference can establish ``ready``.
        """
        dependency_error = self._dependency_status()
        cached = self._weights_cached()
        if dependency_error is None and self._license_missing():
            dependency_error = "license_not_accepted"
        status = dependency_error or (
            "loaded"
            if self._forecaster is not None
            else "cached"
            if cached
            else "weights_missing"
        )
        report = {
            "provider_id": self._provider_id,
            "checkpoint": self._checkpoint,
            "revision": self._revision,
            "code_revision": self._code_revision,
            "device": "cpu",
            "dtype": "float32",
            "status": status,
            "cached": cached if dependency_error is None else False,
            "ready": self._forecaster is not None and dependency_error is None,
            "prepare_command": self._prepare_command,
            "install_command": self._prepare_command,
            "weights_license": self._spec.license_summary if self._spec else "",
            "weights_license_url": (
                f"https://huggingface.co/{self._checkpoint}/blob/{self._revision}/LICENSE"
            ),
        }
        if self._spec is not None:
            report.update(
                label=self._spec.label,
                license_id=self._spec.license_id,
                commercial_use=self._spec.commercial_use,
            )
        return report

    def _license_missing(self) -> bool:
        spec = self._spec
        return (
            spec is not None
            and spec.requires_acceptance is not None
            and not is_accepted(spec.requires_acceptance, spec.revision)
        )

    def _license_gate(self) -> None:
        """Refuse preparation and loading until the user accepts this licence revision."""
        spec = self._spec
        if (
            spec is None
            or spec.requires_acceptance is None
            or not self._license_missing()
        ):
            return
        raise DomainError(
            "license_not_accepted",
            {
                "provider_id": self._provider_id,
                "license": spec.license_id,
                "license_url": spec.license_url,
                "notice": TIMESFM_NON_COMMERCIAL_NOTICE,
                "accept_with": (
                    f"forecast-anything model prepare {self._provider_id} "
                    f"--accept-license {spec.requires_acceptance}"
                ),
            },
        )

    def _require_dependency(self) -> None:
        status = self._dependency_status()
        if status:
            raise DomainError(
                "missing_model_dependency"
                if status == "missing_dependency"
                else "model_code_revision_mismatch",
                {
                    "expected": self._code_revision,
                    "setup": f"Run {self._prepare_command} to install the pinned model code and weights.",
                },
            )

    def _install_model_dependency(self) -> None:
        requirement = self._install_requirement()
        uv = shutil.which("uv")
        command = (
            [uv, "pip", "install", "--python", sys.executable, requirement]
            if uv
            else [sys.executable, "-m", "pip", "install", requirement]
        )
        environment = dict(os.environ)
        if sys.platform.startswith("linux"):
            # PyPI's Linux Torch brings about 4 GB of NVIDIA libraries, and these
            # models run on the CPU. An older uv ignores the variable.
            environment.setdefault("UV_TORCH_BACKEND", "cpu")
            environment.setdefault("PIP_EXTRA_INDEX_URL", CPU_TORCH_INDEX)
        try:
            subprocess.run(command, check=True, capture_output=True, env=environment)
        except (OSError, subprocess.CalledProcessError) as error:
            raise DomainError(
                "model_dependency_install_failed",
                {
                    "prepare_command": self._prepare_command,
                    "error_type": type(error).__name__,
                },
            ) from error

    def prepare_dependencies(self) -> None:
        """Install the pinned inference package explicitly, without downloading weights."""
        if self._dependency_status() is not None:
            self._install_model_dependency()
        self._require_dependency()

    def prepare_model(self) -> dict:
        """Prepare pinned code and weights, verify them, then check that the model loads."""
        self._license_gate()
        self.prepare_dependencies()
        if not self._weights_cached():
            try:
                from huggingface_hub import snapshot_download

                snapshot_download(
                    self._checkpoint,
                    revision=self._revision,
                    allow_patterns=list(WEIGHT_FILES),
                )
            except Exception as error:
                raise DomainError(
                    "model_preparation_failed",
                    {
                        "prepare_command": self._prepare_command,
                        "error_type": type(error).__name__,
                    },
                ) from error
        self._verify_weights()
        self._load()
        return self.check_model()

    def _verify_weights(self) -> None:
        """Check the weight digest once, during preparation, never on each start."""
        if self._spec is None or self._spec.weights_sha256 is None:
            return
        path = self._snapshot_path() / "model.safetensors"
        digest = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                size = 0
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(chunk)
                    size += len(chunk)
        except OSError as error:
            raise DomainError(
                "model_weights_mismatch",
                {"prepare_command": self._prepare_command, "reason": "missing"},
            ) from error
        if (
            digest.hexdigest() != self._spec.weights_sha256
            or size != self._spec.weights_bytes
        ):
            raise DomainError(
                "model_weights_mismatch",
                {"prepare_command": self._prepare_command, "reason": "digest"},
            )

    def verify_cached_model(self) -> None:
        """Load the pinned local model without fetching missing artifacts."""
        self._load()

    def _load(self) -> Any:
        with self._load_lock:
            if self._forecaster is None:
                self._license_gate()
                self._require_dependency()
                if not self._weights_cached():
                    raise DomainError(
                        "model_not_prepared",
                        {
                            "prepare_command": self._prepare_command,
                            "checkpoint": self._checkpoint,
                            "revision": self._revision,
                        },
                    )
                try:
                    self._forecaster = self._load_model()
                except DomainError:
                    raise
                except Exception as error:
                    raise DomainError(
                        "model_load_failed",
                        {
                            "prepare_command": self._prepare_command,
                            "error_type": type(error).__name__,
                        },
                    ) from error
        return self._forecaster

    def release(self) -> None:
        """Drop the loaded model so its memory returns before the next model runs."""
        with self._load_lock:
            self._forecaster = None
        gc.collect()
