"""Contracts for a descriptive comparison of forecasting models on one source.

A comparison never qualifies a watch and never changes the workspace default.
Its verdict names a model only from held-out origins that every model evaluated.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from ..backtesting.contracts import FrozenContract
from ..contracts import BacktestSettings, Identifier, ModelComparisonJobRequest

MAX_MODELS = 5
MIN_MODELS = 2
MIN_COMMON_ORIGINS = 10
VERDICTS = (
    "lowest_error_confirmed",
    "no_clear_winner",
    "baseline_best",
    "insufficient_evidence",
    "insufficient_models",
)


ModelComparisonRequest = ModelComparisonJobRequest


class ComparisonPartition(FrozenContract):
    partition: Literal["exploration", "selection", "final"]
    common_origins: Annotated[int, Field(ge=0, strict=True)]
    model_mae: Annotated[float, Field(ge=0)] | None = None
    baseline_mae: Annotated[float, Field(ge=0)] | None = None
    relative_mae: Annotated[float, Field(ge=0)] | None = None
    # This model's own origins: planned, evaluated, excluded, failed, insufficient.
    planned: Annotated[int, Field(ge=0, strict=True)] = 0
    evaluated: Annotated[int, Field(ge=0, strict=True)] = 0
    excluded: Annotated[int, Field(ge=0, strict=True)] = 0
    failed: Annotated[int, Field(ge=0, strict=True)] = 0
    insufficient: Annotated[int, Field(ge=0, strict=True)] = 0
    # Share of scored cells inside the 0.1-0.9 band; nominal 80%. Null when not scorable.
    covered_cells: Annotated[int, Field(ge=0, strict=True)] = 0
    interval_cells: Annotated[int, Field(ge=0, strict=True)] = 0
    interval_coverage: Annotated[float, Field(ge=0, le=1)] | None = None


class ComparisonModel(FrozenContract):
    model: Identifier
    status: Literal["completed", "failed"]
    error_code: Identifier | None = None
    backtest_id: Identifier | None = None
    partitions: tuple[ComparisonPartition, ...] = ()


class ModelComparisonReport(FrozenContract):
    comparison_id: Identifier
    source_id: Identifier
    source_revision: Identifier
    captured_at: AwareDatetime
    horizon: Annotated[int, Field(ge=1, le=366, strict=True)]
    baseline_period: Annotated[int, Field(ge=1, le=10000, strict=True)]
    settings: BacktestSettings
    models: tuple[ComparisonModel, ...]
    verdict: Literal[
        "lowest_error_confirmed",
        "no_clear_winner",
        "baseline_best",
        "insufficient_evidence",
        "insufficient_models",
    ]
    winner: Identifier | None = None
    verdict_text: str
    descriptive: Literal[True] = True
    qualifies_watch: Literal[False] = False
    assumptions: tuple[str, ...] = ()
