"""Pinned local CPU Timestral adapter; importing this module never imports Torch.

Weights have a Modified MIT license with a restriction above USD 20 million
in global consolidated monthly revenue. Review applicability before loading.
"""

import json
from datetime import UTC
from importlib.metadata import PackageNotFoundError, distribution
from typing import Any

import numpy as np

from ..contracts import DomainError, ForecastRequest
from .base import observation_grid
from .local_model import CPU_TORCH_INDEX, LocalModelProvider
from .models import ModelSpec

__all__ = ["CPU_TORCH_INDEX", "TimestralProvider"]


class TimestralProvider(LocalModelProvider):
    """One lazily loaded checkpoint per provider/worker, with immutable provenance."""

    supports_known_future = True

    def __init__(
        self,
        checkpoint: str,
        revision: str,
        code_revision: str,
        *,
        prepare_command: str = "forecast-anything model prepare",
        provider_id: str = "timestral",
        spec: ModelSpec | None = None,
    ):
        super().__init__(
            provider_id=provider_id,
            checkpoint=checkpoint,
            revision=revision,
            code_revision=code_revision,
            prepare_command=prepare_command,
            label="Timestral",
            assumptions_note=(
                "CPU fp32; official defaults; missing values remain NaN; "
                "marginal quantiles only"
            ),
            spec=spec,
        )

    def _dependency_status(self) -> str | None:
        try:
            package = distribution("timestral")
            distribution("torch")
            provenance = json.loads(package.read_text("direct_url.json") or "{}")
        except PackageNotFoundError:
            return "missing_dependency"
        except (OSError, ValueError, TypeError):
            return "code_revision_mismatch"
        if not isinstance(provenance, dict):
            return "code_revision_mismatch"
        vcs = provenance.get("vcs_info")
        if not isinstance(vcs, dict) or vcs.get("commit_id") != self.code_revision:
            return "code_revision_mismatch"
        return None

    def _install_requirement(self) -> str:
        return f"timestral @ git+https://github.com/mistralai/timestral.git@{self.code_revision}"

    def _load_model(self) -> Any:
        from timestral import TimestralForecaster

        return TimestralForecaster.from_pretrained(
            self.checkpoint,
            revision=self.revision,
            device="cpu",
            local_files_only=True,
        )

    def _known_covariates(
        self, request: ForecastRequest, calendar: tuple, future: tuple
    ) -> tuple[np.ndarray | None, tuple[str, ...]]:
        if request.known_future is None:
            return None, ()
        origin = request.snapshot.as_of.astimezone(UTC)
        snapshot = request.known_future
        if any(o.available_at.astimezone(UTC) > origin for o in snapshot.observations):
            raise DomainError("unavailable_observation", {})
        cov_groups, cov_calendar = observation_grid(snapshot, request.frequency)
        full_calendar = (*calendar, *future)
        if cov_calendar not in (future, full_calendar):
            raise DomainError("incompatible_calendar", {"input": "known_future"})
        known = np.full(
            (1, len(cov_groups), len(full_calendar)), np.nan, dtype=np.float32
        )
        offset = len(calendar) if cov_calendar == future else 0
        for i, s in enumerate(sorted(cov_groups)):
            known[0, i, offset:] = [
                o.value if o.value is not None else np.nan for o in cov_groups[s]
            ]
        return known, tuple(snapshot.assumptions)

    def _infer(
        self, rows: np.ndarray, horizon: int, known: np.ndarray | None
    ) -> tuple[np.ndarray, tuple[float, ...]]:
        context = rows[np.newaxis].astype(np.float32)
        try:
            output = self._forecaster.forecast(
                context,
                prediction_length=horizon,
                observation_mask=np.isfinite(context),
                known_covariates=known,
            )
        except Exception as error:
            raise DomainError(
                "model_inference_failed",
                {"provider_id": self.provider_id, "error_type": type(error).__name__},
            ) from error
        # Official outputs are CPU tensors; fixtures may supply NumPy arrays.
        values = output.quantiles
        if hasattr(values, "detach"):
            values = values.detach().cpu().numpy()
        values = np.asarray(values)
        if values.ndim != 4 or values.shape[0] != 1:
            raise DomainError("invalid_model_output", {})
        levels = tuple(float(v) for v in output.quantile_levels)
        return values[0], levels
