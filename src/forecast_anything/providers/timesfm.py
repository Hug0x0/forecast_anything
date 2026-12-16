"""TimesFM adapters: 2.5 (Apache-2.0) and 3 (non-commercial licence only).

Importing this module never imports torch or a TimesFM package. Each series is
forecast on its own. TimesFM interpolates gaps itself, so missing values are
not rejected here.
"""

from typing import Any

import numpy as np

from ..contracts import DomainError
from .local_model import LocalModelProvider, pinned_package_status
from .models import ModelSpec

QUANTILE_LEVELS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
SHORT_HORIZON = 128
LONG_HORIZON = 1024  # the continuous quantile head supports up to 1024 steps
GAP_NOTE = (
    "gaps are interpolated by the model; forecasts are floored at zero when the "
    "history has no negative values; marginal quantiles only"
)


def _package_pins(spec: ModelSpec) -> tuple[str, str]:
    if spec.package is None or spec.package_version is None:
        raise DomainError("invalid_model_provenance", {"provider_id": spec.provider_id})
    return spec.package, spec.package_version


class _TimesFMProvider(LocalModelProvider):
    def __init__(self, spec: ModelSpec, assumptions_note: str, inference_config: str):
        self._pins = _package_pins(spec)
        super().__init__(
            provider_id=spec.provider_id,
            checkpoint=spec.checkpoint,
            revision=spec.revision,
            code_revision=spec.code_revision,
            prepare_command=spec.prepare_command,
            label=spec.label,
            assumptions_note=assumptions_note,
            spec=spec,
            inference_config=inference_config,
        )

    def _dependency_status(self) -> str | None:
        return pinned_package_status(*self._pins)

    def _install_requirement(self) -> str:
        return f"{self._pins[0]}[torch]=={self._pins[1]}"


class TimesFM25Provider(_TimesFMProvider):
    def __init__(self, spec: ModelSpec):
        super().__init__(
            spec,
            assumptions_note=f"CPU fp32; one series per call; {GAP_NOTE}",
            inference_config=";inference=context=1024,quantile_head=continuous,flip=on",
        )
        self._compiled_horizon: int | None = None

    def _load_model(self) -> Any:
        from timesfm import TimesFM_2p5_200M_torch

        return TimesFM_2p5_200M_torch.from_pretrained(
            str(self._snapshot_path()), torch_compile=False
        )

    def _compile_for(self, horizon: int) -> None:
        from timesfm import ForecastConfig

        target = SHORT_HORIZON if horizon <= SHORT_HORIZON else LONG_HORIZON
        if self._compiled_horizon == target:
            return
        self._forecaster.compile(
            ForecastConfig(
                max_context=1024,
                max_horizon=target,
                normalize_inputs=True,
                use_continuous_quantile_head=True,
                force_flip_invariance=True,
                infer_is_positive=True,
                fix_quantile_crossing=True,
            )
        )
        self._compiled_horizon = target

    def _infer(
        self, rows: np.ndarray, horizon: int, known: np.ndarray | None
    ) -> tuple[np.ndarray, tuple[float, ...]]:
        if horizon > LONG_HORIZON:
            raise DomainError(
                "unsupported_horizon", {"horizon": horizon, "max": LONG_HORIZON}
            )
        self._compile_for(horizon)
        per_series = []
        for row in rows:
            _point, quantiles = self._forecaster.forecast(
                horizon=horizon, inputs=[row.copy()]
            )
            # Column 0 is the mean; columns 1-9 are the deciles 0.1-0.9.
            per_series.append(np.asarray(quantiles)[0, :horizon, 1:10])
        return np.stack(per_series), QUANTILE_LEVELS

    def release(self) -> None:
        super().release()
        self._compiled_horizon = None


class TimesFM3Provider(_TimesFMProvider):
    def __init__(self, spec: ModelSpec):
        super().__init__(
            spec,
            assumptions_note=(
                f"CPU fp32; one series per call; Non-commercial use only; {GAP_NOTE}"
            ),
            inference_config=";inference=batch=1,symmetric_averaging,positive,sorted",
        )

    def _load_model(self) -> Any:
        from timesfm3 import ModelConfig, TimesFM3Evaluator

        return TimesFM3Evaluator(
            ModelConfig(
                checkpoint_path=str(self._snapshot_path()),
                per_core_batch_size=1,
                device="cpu",
                local_files_only=True,
            )
        )

    def _infer(
        self, rows: np.ndarray, horizon: int, known: np.ndarray | None
    ) -> tuple[np.ndarray, tuple[float, ...]]:
        per_series = []
        for row in rows:
            outputs = self._forecaster.predict_batch(
                [row.copy()],
                horizon=horizon,
                return_quantiles=True,
                use_symmetric_averaging=True,
            )
            output = next(iter(outputs))
            if output.quantiles is None:
                raise DomainError("invalid_model_output", {})
            per_series.append(np.asarray(output.quantiles)[:horizon])
        return np.stack(per_series), QUANTILE_LEVELS
