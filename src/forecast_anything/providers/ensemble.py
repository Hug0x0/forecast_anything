"""Causal statistical forecast ensembles using the public provider contract."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import cast

import numpy as np

from ..contracts import (
    Capabilities,
    DomainError,
    ForecastRequest,
    ForecastResult,
    Matrix,
    Representation,
)
from ..evaluation.residual_features import seasonal_naive_scale
from ..temporal import freeze
from .base import ForecastProvider, frequency_step, observation_grid
from .ensemble_combine import (
    ENSEMBLE_REVISION,
    STRATEGIES,
    combine_forecasts,
    quantile_lists,
    require_point,
)
from .ensemble_weights import WeightScope
from .pipeline_backtest import known_future_at
from .pipeline_options import seasonal_period_for_frequency

TIMESTRAL_APPROVALS = {
    "timestral_28m": "FORECAST_ANYTHING_TIMESTRAL_WEIGHTS_APPROVED",
    "timestral_123m": "FORECAST_ANYTHING_TIMESTRAL_123M_WEIGHTS_APPROVED",
}

DEFAULT_MAX_TRAINING_ORIGINS = 32
_OPTION_NAMES = {
    "strategy",
    "members",
    "member_options",
    "max_training_origins",
    "weight_scope",
}


def _scale_period(
    request: ForecastRequest, names: Sequence[str], member_options: Mapping[str, dict]
) -> int:
    configured = [
        member_options[name]["period"]
        for name in names
        if "period" in member_options.get(name, {})
    ]
    return (
        max(configured)
        if configured
        else seasonal_period_for_frequency(request.frequency)
    )


def _request_series_scales(
    request: ForecastRequest, names: Sequence[str], member_options: Mapping[str, dict]
) -> tuple[float, ...]:
    groups, _ = observation_grid(request.snapshot, request.frequency)
    origin = request.snapshot.as_of.astimezone(UTC)
    step = frequency_step(request.frequency)
    period = _scale_period(request, names, member_options)
    return tuple(
        seasonal_naive_scale(
            request.snapshot.observations,
            series_id=series_id,
            origin=origin,
            step=step,
            period=period,
        )
        for series_id in sorted(groups)
    )


class EnsembleProvider:
    """Configurable provider with causal rolling backtests for learned variants."""

    def __init__(
        self,
        members: Mapping[str, ForecastProvider],
        *,
        default_members: Sequence[str] | None = None,
    ):
        if not members:
            raise ValueError("ensemble needs at least one provider")
        self.members = dict(members)
        self.default_members = tuple(default_members or self.members)
        if not self.default_members or set(self.default_members) - self.members.keys():
            raise ValueError("ensemble defaults must identify registered members")

    def capabilities(self) -> Capabilities:
        member_capabilities = [
            member.capabilities() for member in self.members.values()
        ]
        representations: set[Representation] = {"point"}
        # Runtime capabilities describe representations guaranteed for every
        # selectable member, not merely those that some member might emit.
        if member_capabilities and all(
            "marginal_quantiles" in item.representations for item in member_capabilities
        ):
            representations.add("marginal_quantiles")
        return Capabilities(
            provider_id="ensemble",
            provider_revision=ENSEMBLE_REVISION,
            representations=tuple(sorted(representations)),
            supports_known_future=any(
                item.supports_known_future for item in member_capabilities
            ),
        )

    def _backtest_examples(
        self,
        request: ForecastRequest,
        names: Sequence[str],
        member_options: Mapping[str, dict],
        max_origins: int,
        *,
        strategy: str = "mean",
        weight_scope: WeightScope = "series",
    ) -> list[dict]:
        groups, calendar = observation_grid(request.snapshot, request.frequency)
        target_groups = {name: tuple(groups[name]) for name in sorted(groups)}
        min_history = max(
            8 if "autoarima" in names else 2,
            max(
                (member_options.get(name, {}).get("period", 1) for name in names),
                default=1,
            ),
        )
        scale_period = _scale_period(request, names, member_options)
        candidates = []
        for index in range(min_history - 1, len(calendar) - request.horizon):
            origin = calendar[index]
            target_times = calendar[index + 1 : index + 1 + request.horizon]
            if target_times[-1] > request.snapshot.as_of.astimezone(UTC):
                continue
            targets = {
                name: values[index + 1 : index + 1 + request.horizon]
                for name, values in target_groups.items()
            }
            if any(
                len(values) != request.horizon
                or any(
                    item.value is None
                    or item.available_at.astimezone(UTC)
                    > request.snapshot.as_of.astimezone(UTC)
                    for item in values
                )
                for values in targets.values()
            ):
                continue
            history = tuple(
                item
                for values in target_groups.values()
                for item in values[: index + 1]
                if item.event_time.astimezone(UTC) <= origin
                and item.available_at.astimezone(UTC) <= origin
            )
            candidates.append((origin, history, targets))
        examples: list[dict] = []
        for origin, history, targets in candidates[-max_origins:]:
            snapshot = freeze(history, origin, ("ensemble rolling-origin calibration",))
            forecasts = {}
            target_times = tuple(
                origin + (index + 1) * (calendar[1] - calendar[0])
                for index in range(request.horizon)
            )
            known_future = known_future_at(request, origin, target_times)
            for name in names:
                member_request = ForecastRequest(
                    snapshot=snapshot,
                    horizon=request.horizon,
                    frequency=request.frequency,
                    known_future=(
                        known_future
                        if self.members[name].capabilities().supports_known_future
                        else None
                    ),
                    options=member_options.get(name, {}),
                )
                try:
                    forecasts[name] = self.members[name].forecast(member_request)
                except DomainError:
                    forecasts = {}
                    break
            point_forecasts: dict[str, Matrix] = {}
            for name, forecast in forecasts.items():
                if forecast.point is None:
                    point_forecasts.clear()
                    break
                point_forecasts[name] = forecast.point
            if len(point_forecasts) != len(names):
                continue
            first = forecasts[names[0]]
            if any(
                item.series_ids != first.series_ids
                or item.timestamps != first.timestamps
                for item in forecasts.values()
            ):
                continue
            available_at = max(
                item.available_at
                for target_rows in targets.values()
                for item in target_rows
            )
            example: dict = {
                "origin": origin.isoformat(),
                "weight_cache_key": (
                    f"{request.snapshot.snapshot_id}|{origin.isoformat()}|"
                    f"{','.join(first.series_ids)}"
                ),
                "available_at": available_at.isoformat(),
                "series_ids": list(first.series_ids),
                "series_scales": [
                    seasonal_naive_scale(
                        history,
                        series_id=series_id,
                        origin=origin,
                        step=calendar[1] - calendar[0],
                        period=scale_period,
                    )
                    for series_id in first.series_ids
                ],
                "predictions": {
                    name: [list(row) for row in point_forecasts[name]] for name in names
                },
                "quantiles": {
                    name: quantile_lists(forecasts[name].quantiles) for name in names
                },
                "actual": [
                    [item.value for item in targets[series_id]]
                    for series_id in first.series_ids
                ],
                "actual_available_at": [
                    [item.available_at.isoformat() for item in targets[series_id]]
                    for series_id in first.series_ids
                ],
            }
            prior = [
                item
                for item in examples
                if datetime.fromisoformat(item["available_at"]) <= origin
            ]
            combined = combine_forecasts(
                forecasts,
                strategy=strategy,
                training_examples=prior,
                weight_scope=weight_scope,
                series_scales=example["series_scales"],
            )
            example["combined"] = [list(row) for row in require_point(combined)]
            example["combined_quantiles"] = quantile_lists(combined.quantiles)
            examples.append(example)
        return examples

    def validate_options(self, options: dict) -> None:
        """Refuse unknown options before any member runs (also used at submission)."""
        unsupported = set(options) - _OPTION_NAMES
        if unsupported:
            raise DomainError("unsupported_options", {"options": sorted(unsupported)})

    def forecast(self, request: ForecastRequest) -> ForecastResult:
        request = ForecastRequest.model_validate(request.model_dump())
        self.validate_options(request.options)
        strategy = request.options.get("strategy", "mean")
        if strategy not in STRATEGIES:
            raise DomainError("invalid_ensemble_strategy", {})
        weight_scope = request.options.get("weight_scope", "series")
        if not isinstance(weight_scope, str) or weight_scope not in {
            "series",
            "global",
        }:
            raise DomainError("invalid_ensemble_weight_scope", {})
        weight_scope = cast(WeightScope, weight_scope)
        raw_names = request.options.get("members", list(self.default_members))
        if (
            not isinstance(raw_names, list)
            or not raw_names
            or any(not isinstance(name, str) for name in raw_names)
            or len(set(raw_names)) != len(raw_names)
            or set(raw_names) - self.members.keys()
        ):
            raise DomainError("invalid_ensemble_members", {})
        names = tuple(raw_names)
        for name in names:
            approval = TIMESTRAL_APPROVALS.get(name)
            if approval and os.environ.get(approval) != "1":
                raise DomainError(
                    "timestral_weights_not_approved",
                    {"provider_id": name, "required_environment_variable": approval},
                )
        member_options = request.options.get("member_options", {})
        if not isinstance(member_options, dict) or set(member_options) - set(names):
            raise DomainError("invalid_ensemble_member_options", {})
        if any(not isinstance(value, dict) for value in member_options.values()):
            raise DomainError("invalid_ensemble_member_options", {})
        component_forecasts = {
            name: self.members[name].forecast(
                request.model_copy(
                    update={
                        "options": member_options.get(name, {}),
                        "known_future": (
                            request.known_future
                            if self.members[name].capabilities().supports_known_future
                            else None
                        ),
                    }
                )
            )
            for name in names
        }
        limit = request.options.get(
            "max_training_origins", DEFAULT_MAX_TRAINING_ORIGINS
        )
        if type(limit) is not int or not 1 <= limit <= DEFAULT_MAX_TRAINING_ORIGINS:
            raise DomainError("invalid_ensemble_calibration_limit", {})
        examples = self._backtest_examples(
            request,
            names,
            member_options,
            limit,
            strategy=strategy,
            weight_scope=weight_scope,
        )
        try:
            result = combine_forecasts(
                component_forecasts,
                strategy=strategy,
                training_examples=examples,
                weight_scope=weight_scope,
                series_scales=_request_series_scales(request, names, member_options),
            )
        except (TypeError, ValueError, KeyError, np.linalg.LinAlgError) as error:
            raise DomainError("invalid_ensemble_training_data", {}) from error
        return result.model_copy(
            update={
                "assumptions": (*request.snapshot.assumptions, result.assumptions[-1])
            }
        )
