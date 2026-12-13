"""Deterministic seasonal repetition with explicit period and no imputation.

Each forecast position repeats the latest observed value at its seasonal position
in the last season. If that value is missing, the provider looks back whole periods
(t-p, t-2p, ... up to SEASONAL_LOOKBACK_PERIODS periods) and uses the most recent
observed value it finds. It fails with missing_observation only when every
candidate in that window is missing. A fallback is recorded in the result's
assumptions; a forecast that needs no fallback is unchanged.
"""

from collections.abc import Sequence
from datetime import UTC

from ..contracts import Capabilities, DomainError, ForecastRequest, ForecastResult
from .base import frequency_step, observation_grid

SEASONAL_LOOKBACK_PERIODS = 4


def _period(value: object) -> int:
    if type(value) is not int or value <= 0:
        raise DomainError("invalid_period", {"period": value})
    return value


def _latest_observed(
    values: Sequence[float | None], period: int, position: int
) -> tuple[float, int] | None:
    """Return (value, periods_back) for the latest observed value at a season position.

    ``values`` ends with the last season, so ``position`` of that season is
    ``values[len(values) - period + position]`` and each earlier period sits
    ``period`` positions before it. ``periods_back`` is 1 for the last season
    itself. Returns None when no candidate in the window is observed.
    """
    for periods_back in range(1, SEASONAL_LOOKBACK_PERIODS + 1):
        index = len(values) - periods_back * period + position
        if index < 0:
            break
        value = values[index]
        if value is not None:
            return value, periods_back
    return None


class SeasonalNaiveProvider:
    def __init__(self, period: int):
        self.period = _period(period)

    def capabilities(self) -> Capabilities:
        return Capabilities(
            provider_id="seasonal_naive",
            provider_revision="1",
            representations=("point",),
            supports_known_future=False,
        )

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
        period = _period(request.options.get("period", self.period))
        groups, calendar = observation_grid(request.snapshot, request.frequency)
        if calendar[-1] > request.snapshot.as_of.astimezone(UTC):
            raise DomainError("future_history", {})
        if len(calendar) < period:
            raise DomainError(
                "insufficient_history", {"required": period, "actual": len(calendar)}
            )
        series_ids = tuple(sorted(groups))
        point = []
        fallbacks = []
        for series_id in series_ids:
            values = [o.value for o in groups[series_id]]
            # Only the positions the horizon repeats need a value.
            season, backs = [], []
            for position in range(min(period, request.horizon)):
                found = _latest_observed(values, period, position)
                if found is None:
                    raise DomainError("missing_observation", {"series_id": series_id})
                season.append(found[0])
                backs.append(found[1])
            fallen_back = [back for back in backs if back > 1]
            if fallen_back:
                fallbacks.append(
                    f"series {series_id}: {len(fallen_back)} position(s), "
                    f"deepest {max(fallen_back)} period(s) back"
                )
            point.append(tuple(season[i % period] for i in range(request.horizon)))
        capability = self.capabilities()
        step = frequency_step(request.frequency)
        assumptions = (
            *request.snapshot.assumptions,
            f"seasonal_naive period={period}; fixed UTC calendar; no imputation",
        )
        if fallbacks:
            assumptions = (
                *assumptions,
                "seasonal_naive missing_day_fallback (no imputation): a missing seasonal "
                "source takes the latest observed value at the same position within "
                f"{SEASONAL_LOOKBACK_PERIODS} periods back; " + "; ".join(fallbacks),
            )
        return ForecastResult(
            provider_id=capability.provider_id,
            provider_revision=capability.provider_revision,
            series_ids=series_ids,
            timestamps=tuple(
                calendar[-1] + step * (i + 1) for i in range(request.horizon)
            ),
            units=tuple(groups[s][0].unit for s in series_ids),
            point=tuple(point),
            quantiles=None,
            paths=None,
            sample_group_id=None,
            assumptions=assumptions,
        )
