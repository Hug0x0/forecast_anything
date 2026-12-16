"""Forecast contract shared by pinned local model adapters.

The mixin validates options, dates and inputs, runs the subclass inference, and
checks every output before it becomes a ForecastResult. No model package is
imported here.
"""

import itertools
from datetime import UTC
from typing import Any

import numpy as np

from ..contracts import (
    Capabilities,
    DomainError,
    ForecastRequest,
    ForecastResult,
)
from .base import frequency_step, observation_grid


class ForecastContract:
    """Methods that turn a ForecastRequest into a validated ForecastResult."""

    _provider_id: str
    _checkpoint: str
    _revision: str
    _code_revision: str
    _label: str
    _assumptions_note: str

    # Hooks that each adapter implements; declared here for the type checker.
    def capabilities(self) -> Capabilities:
        raise NotImplementedError

    def _load(self) -> Any:
        raise NotImplementedError

    def _known_covariates(
        self, request: ForecastRequest, calendar: tuple, future: tuple
    ) -> tuple[np.ndarray | None, tuple[str, ...]]:
        raise NotImplementedError

    def _infer(
        self, rows: np.ndarray, horizon: int, known: np.ndarray | None
    ) -> tuple[np.ndarray, tuple[float, ...]]:
        raise NotImplementedError

    def validate_options(self, options: dict) -> None:
        """These models accept no options; checked before any model work."""
        if options:
            raise DomainError("unsupported_options", {"options": sorted(options)})

    # Forecast contract.

    def forecast(self, request: ForecastRequest) -> ForecastResult:
        request = ForecastRequest.model_validate(request.model_dump())
        self.validate_options(request.options)
        origin = request.snapshot.as_of.astimezone(UTC)
        # Check before grid validation or any optional import/download.
        if any(
            o.event_time.astimezone(UTC) > origin for o in request.snapshot.observations
        ):
            raise DomainError("future_history", {})
        groups, calendar = observation_grid(request.snapshot, request.frequency)
        series_ids = tuple(sorted(groups))
        rows = np.array(
            [
                [o.value if o.value is not None else np.nan for o in groups[s]]
                for s in series_ids
            ],
            dtype=np.float32,
        )
        if not np.isfinite(rows).any(axis=-1).all():
            raise DomainError("missing_observation", {})
        step = frequency_step(request.frequency)
        future = tuple(calendar[-1] + step * (i + 1) for i in range(request.horizon))
        known, extra_assumptions = self._known_covariates(request, calendar, future)
        self._load()
        values, levels = self._checked_inference(rows, request.horizon, known)
        quantiles = {
            str(q): tuple(tuple(float(v) for v in row) for row in values[:, :, i])
            for i, q in enumerate(levels)
        }
        caps = self.capabilities()
        return ForecastResult(
            provider_id=caps.provider_id,
            provider_revision=caps.provider_revision,
            series_ids=series_ids,
            timestamps=future,
            units=tuple(groups[s][0].unit for s in series_ids),
            point=quantiles["0.5"],
            quantiles=quantiles,
            paths=None,
            sample_group_id=None,
            assumptions=(
                *request.snapshot.assumptions,
                *extra_assumptions,
                f"{self._label} checkpoint={self._checkpoint}@{self._revision}; "
                f"code={self._code_revision}; {self._assumptions_note}",
            ),
        )

    def _checked_inference(
        self, rows: np.ndarray, horizon: int, known: np.ndarray | None
    ) -> tuple[np.ndarray, tuple[float, ...]]:
        try:
            values, levels = self._infer(rows, horizon, known)
        except DomainError:
            raise
        except Exception as error:
            raise DomainError(
                "model_inference_failed",
                {"provider_id": self._provider_id, "error_type": type(error).__name__},
            ) from error
        values = np.asarray(values)
        levels = tuple(float(v) for v in levels)
        if (
            values.shape != (rows.shape[0], horizon, len(levels))
            or not np.isfinite(values).all()
            or 0.5 not in levels
            or len(set(levels)) != len(levels)
            or any(not 0 < q < 1 for q in levels)
            or any(b <= a for a, b in itertools.pairwise(levels))
            or (np.diff(values, axis=-1) < 0).any()
        ):
            raise DomainError("invalid_model_output", {})
        return values, levels
