"""Daily installs of one PHP package, as Packagist's statistics page reports them."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..contracts import DomainError
from .public_values import count, day, invalid_data

_VENDOR = r"[A-Za-z0-9]+(?:[_.-][A-Za-z0-9]+)*"
_PACKAGE = r"[A-Za-z0-9]+(?:(?:[_.]|--?)[A-Za-z0-9]+)*"


def packagist_target(target: str) -> str:
    name = target.strip()
    if len(name) > 200 or not re.fullmatch(f"{_VENDOR}/{_PACKAGE}", name):
        raise DomainError("invalid_public_target", {"provider": "packagist_downloads"})
    return name.lower()


def packagist_url(target: str, start: date) -> str:
    return (
        f"https://packagist.org/packages/{target}/stats/all.json"
        f"?average=daily&from={start}"
    )


def packagist_rows(
    payload: Any, target: str, start: date, end: date
) -> list[tuple[date, int]]:
    """Read the parallel lists, without the zeros that precede the first count."""
    labels = payload.get("labels") if isinstance(payload, dict) else None
    series = payload.get("values") if isinstance(payload, dict) else None
    # The counts sit under the package's name, which older packages may capitalize.
    if not isinstance(series, dict) or [name.lower() for name in series] != [target]:
        raise invalid_data()
    (values,) = series.values()
    if (
        not isinstance(labels, list)
        or not isinstance(values, list)
        or len(labels) != len(values)
    ):
        raise invalid_data()
    rows = sorted(
        (day(label), count(value)) for label, value in zip(labels, values, strict=True)
    )
    rows = [row for row in rows if start <= row[0] <= end]
    first = next((index for index, row in enumerate(rows) if row[1]), len(rows))
    return rows[first:]
