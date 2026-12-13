"""Seasonal reference forecasters backed by the optional StatsForecast extra."""

from datetime import UTC

import numpy as np

from ..contracts import Capabilities, DomainError, ForecastRequest, ForecastResult
from .base import frequency_step, observation_grid


class _ClassicalProvider:
    provider_id = "classical"
    provider_revision = "classical-v2"
    min_history = 2
    assumption: str

    def capabilities(self) -> Capabilities:
        return Capabilities(
            provider_id=self.provider_id,
            provider_revision=self.provider_revision,
            representations=("point",),
            supports_known_future=False,
        )

    def _forecast(self, values: np.ndarray, horizon: int, period: int) -> np.ndarray:
        raise NotImplementedError

    def validate_options(self, options: dict) -> None:
        """Refuse unknown options before any data is read (also used at submission)."""
        unsupported = set(options) - {"period"}
        if unsupported:
            raise DomainError("unsupported_options", {"options": sorted(unsupported)})

    def forecast(self, request: ForecastRequest) -> ForecastResult:
        request = ForecastRequest.model_validate(request.model_dump())
        if request.known_future is not None:
            raise DomainError("unsupported_known_future", {})
        self.validate_options(request.options)
        period = request.options.get("period", 1)
        if type(period) is not int or not 1 <= period <= 10000:
            raise DomainError("invalid_seasonal_period", {"period": period})
        groups, calendar = observation_grid(request.snapshot, request.frequency)
        if calendar[-1] > request.snapshot.as_of.astimezone(UTC):
            raise DomainError("future_history", {})
        series_ids = tuple(sorted(groups))
        forecasts = []
        for series_id in series_ids:
            raw_values = [observation.value for observation in groups[series_id]]
            if any(value is None for value in raw_values):
                raise DomainError("missing_observation", {"series_id": series_id})
            values = np.asarray(raw_values, dtype=np.float64)
            if not np.isfinite(values).all():
                raise DomainError("invalid_model_output", {})
            required = max(self.min_history, period * 2 if period > 1 else 2)
            if len(values) < required:
                raise DomainError(
                    "insufficient_history",
                    {"required": required, "actual": len(values)},
                )
            try:
                point = np.asarray(
                    self._forecast(values, request.horizon, period), dtype=np.float64
                )
            except (ImportError, ModuleNotFoundError) as error:
                raise DomainError(
                    "statistical_dependency_missing", {"extra": "statistical"}
                ) from error
            except DomainError:
                raise
            except Exception as error:
                raise DomainError(
                    "statistical_model_failed",
                    {
                        "provider_id": self.provider_id,
                        "error_type": type(error).__name__,
                    },
                ) from error
            if point.shape != (request.horizon,) or not np.isfinite(point).all():
                raise DomainError("invalid_model_output", {})
            forecasts.append(tuple(float(value) for value in point))

        capability = self.capabilities()
        step = frequency_step(request.frequency)
        return ForecastResult(
            provider_id=capability.provider_id,
            provider_revision=capability.provider_revision,
            series_ids=series_ids,
            timestamps=tuple(
                calendar[-1] + step * (index + 1) for index in range(request.horizon)
            ),
            units=tuple(groups[series_id][0].unit for series_id in series_ids),
            point=tuple(forecasts),
            quantiles=None,
            paths=None,
            sample_group_id=None,
            assumptions=(
                *request.snapshot.assumptions,
                f"{self.assumption}; period={period}",
            ),
        )


class ETSProvider(_ClassicalProvider):
    """AICc AutoETS with additive seasonality and a damped selected trend."""

    provider_id = "ets"
    provider_revision = "ets-auto-seasonal-aicc-damped-v2"
    assumption = "StatsForecast AutoETS AICc with damped trend"

    def _forecast(self, values: np.ndarray, horizon: int, period: int) -> np.ndarray:
        from .classical_statsforecast import forecast

        return forecast("ets", values, horizon, period)


class ThetaProvider(_ClassicalProvider):
    """Standard Theta with classical additive deseasonalization when justified."""

    provider_id = "theta"
    provider_revision = "theta-standard-classical-seasonality-test-v3"
    assumption = "StatsForecast Theta with classical seasonality test"

    def _forecast(self, values: np.ndarray, horizon: int, period: int) -> np.ndarray:
        from .classical_statsforecast import forecast

        return forecast("theta", values, horizon, period)


class AutoARIMAProvider(_ClassicalProvider):
    """AICc AutoARIMA with seasonal differencing/order search."""

    provider_id = "autoarima"
    provider_revision = "autoarima-seasonal-aicc-ocsb-bounded-css-v6"
    assumption = (
        "StatsForecast seasonal AutoARIMA AICc using OCSB/CSS on up to 12 long cycles"
    )
    min_history = 8

    def _forecast(self, values: np.ndarray, horizon: int, period: int) -> np.ndarray:
        from .classical_statsforecast import forecast

        return forecast("autoarima", values, horizon, period)
