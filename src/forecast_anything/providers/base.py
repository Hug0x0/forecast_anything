"""Provider protocol and shared validation for fixed UTC numerical calendars."""

import itertools
import re
from datetime import UTC, datetime, timedelta
from typing import Protocol

from ..contracts import (
    Capabilities,
    DomainError,
    ForecastRequest,
    ForecastResult,
    Observation,
    Snapshot,
)


class ForecastProvider(Protocol):
    def capabilities(self) -> Capabilities: ...
    def forecast(self, request: ForecastRequest) -> ForecastResult: ...


def frequency_step(frequency: str) -> timedelta:
    match = re.fullmatch(r"([1-9][0-9]*)(min|mo|[hdw])", frequency)
    if match is None:
        raise DomainError("unsupported_frequency", {"frequency": frequency})
    count, unit = int(match.group(1)), match.group(2)
    if unit == "mo":
        # The forecast contract uses a fixed grid; prepared monthly panels use 30 days.
        unit, count = "days", count * 30
    else:
        unit = {"h": "hours", "d": "days", "w": "weeks", "min": "minutes"}[unit]
    try:
        return timedelta(**{unit: count})
    except OverflowError as error:
        raise DomainError("unsupported_frequency", {"frequency": frequency}) from error


def observation_grid(
    snapshot: Snapshot, frequency: str
) -> tuple[dict[str, list[Observation]], tuple[datetime, ...]]:
    """Return sorted series histories after checking availability and aligned grids.

    Event times may lie in the future for known-future covariates; callers decide
    whether this snapshot is history or a future calendar. No resampling occurs.
    """
    step = frequency_step(frequency)
    groups: dict[str, list[Observation]] = {}
    for observation in snapshot.observations:
        if observation.available_at.astimezone(UTC) > snapshot.as_of.astimezone(UTC):
            raise DomainError(
                "unavailable_observation", {"series_id": observation.series_id}
            )
        groups.setdefault(observation.series_id, []).append(observation)
    if not groups:
        raise DomainError("empty_history", {})
    calendar: tuple[datetime, ...] = ()
    for series_id, observations in groups.items():
        observations.sort(key=lambda o: o.event_time.astimezone(UTC))
        timestamps = tuple(o.event_time.astimezone(UTC) for o in observations)
        if any(b - a != step for a, b in itertools.pairwise(timestamps)):
            raise DomainError("irregular_calendar", {"series_id": series_id})
        if len({o.unit for o in observations}) != 1:
            raise DomainError("incompatible_units", {"series_id": series_id})
        if calendar and timestamps != calendar:
            raise DomainError("incompatible_calendar", {"series_id": series_id})
        calendar = timestamps
    return groups, calendar
