"""Chronos-3 adapter (Amazon, Apache-2.0); importing this module never imports torch.

Each series is forecast on its own. Cross-learning is off because the library's
default (True) would let series in the same request influence each other.
"""

from typing import Any

import numpy as np

from ..contracts import DomainError
from .local_model import LocalModelProvider, pinned_package_status
from .models import ModelSpec


def _package_pins(spec: ModelSpec) -> tuple[str, str]:
    if spec.package is None or spec.package_version is None:
        raise DomainError("invalid_model_provenance", {"provider_id": spec.provider_id})
    return spec.package, spec.package_version


QUANTILE_LEVELS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


class Chronos3Provider(LocalModelProvider):
    def __init__(self, spec: ModelSpec):
        self._pins = _package_pins(spec)
        super().__init__(
            provider_id=spec.provider_id,
            checkpoint=spec.checkpoint,
            revision=spec.revision,
            code_revision=spec.code_revision,
            prepare_command=spec.prepare_command,
            label=spec.label,
            assumptions_note=(
                "CPU fp32; one series per call; cross-learning off; "
                "missing values remain NaN; quantiles 0.1-0.9; marginal quantiles only"
            ),
            spec=spec,
            inference_config=";inference=cross_learning=False,levels=0.1-0.9",
        )

    def _dependency_status(self) -> str | None:
        return pinned_package_status(*self._pins)

    def _install_requirement(self) -> str:
        return f"{self._pins[0]}=={self._pins[1]}"

    def _load_model(self) -> Any:
        import torch
        from chronos import Chronos3Pipeline

        return Chronos3Pipeline.from_pretrained(
            str(self._snapshot_path()), device_map="cpu", dtype=torch.float32
        )

    def _infer(
        self, rows: np.ndarray, horizon: int, known: np.ndarray | None
    ) -> tuple[np.ndarray, tuple[float, ...]]:
        pipeline = self._forecaster
        per_series = []
        for row in rows:
            quantiles, _mean = pipeline.predict_quantiles(
                [row.copy()],
                prediction_length=horizon,
                quantile_levels=list(QUANTILE_LEVELS),
                cross_learning=False,
            )
            values = quantiles[0]
            if hasattr(values, "detach"):
                values = values.detach().cpu().numpy()
            per_series.append(np.asarray(values)[0])
        return np.stack(per_series), QUANTILE_LEVELS
