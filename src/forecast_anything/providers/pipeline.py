"""Product provider composing members, constrained weights, Ridge, and conformal."""

import os
from collections.abc import Mapping, Sequence

import numpy as np

from ..contracts import (
    Capabilities,
    DomainError,
    ForecastRequest,
    ForecastResult,
    Representation,
)
from ..evaluation.residual_correction import correct_forecast
from .base import ForecastProvider
from .calendar_member import CalendarCovariateMember
from .ensemble import TIMESTRAL_APPROVALS, EnsembleProvider
from .ensemble_combine import combine_forecasts
from .pipeline_auto import (
    TIMESTRAL_28M,
    TIMESTRAL_123M,
    calendar_member_name,
    select_pipeline_candidate,
)
from .pipeline_backtest import PIPELINE_REVISION, build_development_outputs
from .pipeline_calibration import calibrate_forecast
from .pipeline_candidates import calibration_history
from .pipeline_options import (
    DEFAULT_PIPELINE_MEMBERS,
    PipelineOptions,
    seasonal_period_for_frequency,
)


class ForecastPipelineProvider:
    """Select members and compose only causal development outputs for calibration."""

    def __init__(self, members: Mapping[str, ForecastProvider]):
        if not members:
            raise ValueError("pipeline requires at least one forecast member")
        self.members = dict(members)
        defaults = tuple(
            name for name in DEFAULT_PIPELINE_MEMBERS if name in self.members
        )
        if not defaults:
            defaults = tuple(self.members)
        self.ensemble = EnsembleProvider(self.members, default_members=defaults)

    def capabilities(self) -> Capabilities:
        capabilities = [member.capabilities() for member in self.members.values()]
        representations: set[Representation] = {"point"}
        # Capabilities are a guarantee to the runtime, which validates every
        # declared representation on each run. A mixed member registry can
        # select a point-only member, so quantiles are guaranteed only when
        # every selectable member can provide them.
        if capabilities and all(
            "marginal_quantiles" in item.representations for item in capabilities
        ):
            representations.add("marginal_quantiles")
        return Capabilities(
            provider_id="pipeline",
            provider_revision=PIPELINE_REVISION,
            representations=tuple(sorted(representations)),
            supports_known_future=any(
                item.supports_known_future for item in capabilities
            ),
        )

    def _options(self, request: ForecastRequest) -> PipelineOptions:
        return PipelineOptions.parse(request.options, set(self.members))

    @staticmethod
    def _check_approval(options: PipelineOptions) -> None:
        for name in options.members:
            variable = TIMESTRAL_APPROVALS.get(name)
            if variable and os.environ.get(variable) != "1":
                raise DomainError(
                    "timestral_weights_not_approved",
                    {"provider_id": name, "required_environment_variable": variable},
                )

    def _candidate_members(self, options: PipelineOptions) -> tuple[str, ...]:
        """Add the 123M member only for auto-selection when its gate is active."""
        if (
            not options.auto_select
            or TIMESTRAL_123M in options.members
            or TIMESTRAL_123M not in self.members
            or os.environ.get(TIMESTRAL_APPROVALS[TIMESTRAL_123M]) != "1"
        ):
            return options.members
        return (*options.members, TIMESTRAL_123M)

    def _calendar_members(
        self, options: PipelineOptions, members: tuple[str, ...]
    ) -> dict[str, CalendarCovariateMember]:
        """Calendar-covariate variants of the Timestral members, when enabled."""
        if options.calendar_covariates != "auto":
            return {}
        found = {}
        for base in (TIMESTRAL_28M, TIMESTRAL_123M):
            if base in members:
                name = calendar_member_name(base)
                found[name] = CalendarCovariateMember(
                    name, self.members[base], holiday_calendar=options.holiday_calendar
                )
        return found

    @staticmethod
    def _pipeline_output(
        result: ForecastResult, assumptions: Sequence[str]
    ) -> ForecastResult:
        return result.model_copy(
            update={
                "provider_id": "pipeline",
                "provider_revision": PIPELINE_REVISION,
                "assumptions": (*result.assumptions, *assumptions),
            }
        )

    def _composed(
        self,
        request: ForecastRequest,
        options: PipelineOptions,
        forecasts: dict[str, ForecastResult],
        examples: Sequence[dict],
    ) -> ForecastResult:
        """Compose the fixed pipeline with its residual gate and optional calibration."""
        reference = next(iter(forecasts.values()))
        correction, features, series_scales, gate, _, rows = build_development_outputs(
            request, examples, options, reference.timestamps
        )
        base = combine_forecasts(
            forecasts,
            strategy=options.strategy,
            training_examples=examples,
            weight_scope=options.weight_scope,
            series_scales=series_scales,
            provider_id="pipeline",
            provider_revision=PIPELINE_REVISION,
        )
        candidate = base
        if correction is not None and gate["apply"]:
            candidate = correct_forecast(base, correction, features, series_scales)
        result = candidate if options.residual_correction and gate["apply"] else base
        calibration_applied = False
        if options.calibration != "none" and result.quantiles is not None:
            history = calibration_history(
                rows,
                lambda row: row["corrected"] if gate["apply"] else row["base"],
            )
            result = calibrate_forecast(
                result,
                history,
                method=options.calibration,
                gamma=options.aci_gamma,
                origin=request.snapshot.as_of,
            )
            calibration_applied = True
        return self._pipeline_output(
            result,
            (
                f"pipeline residual_safety_gate={gate['reason']}; apply={gate['apply']}",
                f"pipeline_auto_selection=disabled; residual_applied={options.residual_correction and gate['apply']}; calibration_applied={calibration_applied}",
            ),
        )

    def forecast(self, request: ForecastRequest) -> ForecastResult:
        request = ForecastRequest.model_validate(request.model_dump())
        options = self._options(request)
        self._check_approval(options)
        base_members = self._candidate_members(options)
        calendar = self._calendar_members(options, base_members)
        members = (*base_members, *calendar)
        registry = {**self.members, **calendar}
        ensemble = (
            self.ensemble
            if not calendar
            else EnsembleProvider(registry, default_members=members)
        )
        member_options = {
            name: dict(options.member_options.get(name, {})) for name in members
        }
        declared_period = options.seasonal_period or next(
            (
                value["period"]
                for value in member_options.values()
                if type(value.get("period")) is int and value["period"] > 0
            ),
            None,
        )
        default_period = seasonal_period_for_frequency(
            request.frequency, declared_period
        )
        for name in ("ets", "theta", "autoarima"):
            if name in members:
                member_options[name].setdefault("period", default_period)
        needs_examples = (
            options.auto_select
            or options.strategy in {"error_weighted", "stacking"}
            or options.residual_correction
            or options.calibration != "none"
        )
        examples = (
            ensemble._backtest_examples(
                request,
                members,
                member_options,
                options.max_training_origins,
                strategy=options.strategy,
                weight_scope=options.weight_scope,
            )
            if needs_examples
            else ()
        )
        forecasts = {}
        for name in members:
            member = registry[name]
            member_request = request.model_copy(
                update={
                    "options": member_options.get(name, {}),
                    "known_future": (
                        request.known_future
                        if member.capabilities().supports_known_future
                        else None
                    ),
                }
            )
            forecasts[name] = member.forecast(member_request)
        try:
            if options.auto_select:
                chosen, decision = select_pipeline_candidate(
                    request, options, forecasts, list(examples)
                )
                result = self._pipeline_output(chosen, (decision,))
            else:
                result = self._composed(request, options, forecasts, examples)
        except DomainError:
            raise
        except (TypeError, ValueError, KeyError, np.linalg.LinAlgError) as error:
            raise DomainError("pipeline_training_failed", {}) from error
        return result.model_copy(
            update={
                "assumptions": (
                    *result.assumptions,
                    f"pipeline strategy={options.strategy}; weight_scope={options.weight_scope}; "
                    f"members={','.join(members)}; residual={options.residual_correction}; "
                    f"calibration={options.calibration}",
                ),
            }
        )
