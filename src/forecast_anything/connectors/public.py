"""Named daily series from npm, PyPI, Wikipedia and Packagist.

The core, not the caller, fixes each provider's host, URL, mapping and
availability delay. A public source therefore cannot widen what the connector
fetches, or make a value usable before its provider publishes it. Requests carry
no credentials. Targets are package names, article titles or language codes.

Each value is a UTC calendar-day total, labelled with its date. It counts as
usable one full day after its day closes, a conservative bound on how late the
provider publishes. History is the provider's current data: earlier vintages are
unavailable, so a value the provider later corrects is a revision of the source.

npm reports zero downloads for every package on days its counter was down. A
package's zero on a day the registry-wide total is also zero is therefore a
missing value, never a measured zero. The registry total alone is not enough:
npm also reports it as zero on days when packages have real counts.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener

from ..contracts import DomainError, PublicSourceRequest, SourceSpec
from .http_json import _origin, _OriginRedirect
from .packagist import packagist_rows, packagist_target, packagist_url
from .public_values import count as _count
from .public_values import day as _day
from .public_values import invalid_data as _invalid_data

USER_AGENT = (
    "forecast-anything (+https://github.com/francescogabrieli/forecast_anything)"
)
_HOSTS = frozenset({"api.npmjs.org", "packagist.org", "pypistats.org", "wikimedia.org"})
_MAX_BYTES = 5 * 1024 * 1024
_NPM_CHUNK_DAYS = 500  # npm silently truncates ranges longer than 18 months.
_WIKIPEDIA_LANGUAGE = r"[a-z]{2,3}(?:-[a-z]{2,10})?"
_DEFAULT_HISTORY_DAYS = 730
_DELAY = "2d"
_MISSING = ""  # The mapping's missing-value sentinel; providers never emit it.
_COMMON = (
    "Public series history is the provider's current data; earlier vintages are "
    "unavailable.",
    "Each daily value is a UTC calendar-day total, assumed usable one day after "
    "its day closes.",
)


def fetch_json(url: str) -> Any:
    """GET one JSON document from an allowlisted provider host over HTTPS."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in _HOSTS:
        raise DomainError("source_unavailable", {"reason": "invalid_location"})
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    try:
        opener = build_opener(_OriginRedirect(_origin(url)))
        with opener.open(Request(url, headers=headers), timeout=15) as response:  # noqa: S310 - HTTPS and an allowlisted host are required above
            payload = response.read(_MAX_BYTES + 1)
        if len(payload) > _MAX_BYTES:
            raise DomainError("source_unavailable", {"reason": "response_too_large"})
        return json.loads(payload)
    except HTTPError as error:
        reason = {404: "public_target_not_found", 429: "rate_limited"}.get(
            error.code, "http_read_failed"
        )
        raise DomainError(
            "source_unavailable", {"status": error.code, "reason": reason}
        ) from None
    except (URLError, OSError, HTTPException, ValueError, UnicodeError):
        raise DomainError(
            "source_unavailable", {"reason": "http_read_failed"}
        ) from None


def _today() -> date:
    return datetime.now(UTC).date()


def _npm_target(target: str) -> str:
    name = target.strip()
    if len(name) > 214 or not re.fullmatch(
        r"(?:@[a-z0-9][a-z0-9._~-]*/)?[a-z0-9][a-z0-9._~-]*", name
    ):
        raise DomainError("invalid_public_target", {"provider": "npm_downloads"})
    return name


def _npm_days(url: str) -> list[tuple[date, int]]:
    data = fetch_json(url)
    days = data.get("downloads") if isinstance(data, dict) else None
    if not isinstance(days, list):
        raise _invalid_data()
    rows = []
    for item in days:
        if not isinstance(item, dict):
            raise _invalid_data()
        rows.append((_day(item.get("day")), _count(item.get("downloads"))))
    return rows


def _npm_rows(target: str, start: date, end: date) -> list[tuple[date, int | None]]:
    rows: list[tuple[date, int | None]] = []
    while start <= end:
        stop = min(end, start + timedelta(days=_NPM_CHUNK_DAYS - 1))
        base = f"https://api.npmjs.org/downloads/range/{start}:{stop}"
        # Both zero means npm's counter was down. The registry total alone is
        # zero on some days when packages have real counts, so it never hides a
        # package's own non-zero value.
        outages = {day for day, total in _npm_days(base) if total == 0}
        for day, value in _npm_days(f"{base}/{target}"):
            rows.append((day, None if value == 0 and day in outages else value))
        start = stop + timedelta(days=1)
    return rows


def _pypi_target(target: str) -> str:
    name = target.strip()
    if len(name) > 200 or not re.fullmatch(
        r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?", name
    ):
        raise DomainError("invalid_public_target", {"provider": "pypi_downloads"})
    return re.sub(r"[-_.]+", "-", name).lower()


def _pypi_rows(target: str, start: date, end: date) -> list[tuple[date, int]]:
    data = fetch_json(
        f"https://pypistats.org/api/packages/{target}/overall?mirrors=false"
    )
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise _invalid_data()
    rows = []
    for item in items:
        if not isinstance(item, dict):
            raise _invalid_data()
        if item.get("category") != "without_mirrors":
            continue
        day = _day(item.get("date"))
        if start <= day <= end:
            rows.append((day, _count(item.get("downloads"))))
    return rows


def _wikipedia_target(target: str) -> str:
    match = re.fullmatch(rf"\s*({_WIKIPEDIA_LANGUAGE}):(.+?)\s*", target)
    language, title = (match.group(1), match.group(2)) if match else ("", "")
    title = title.strip().replace(" ", "_")
    if not title or len(title) > 255 or re.search(r"[#<>\[\]{}|\x00-\x1f\x7f]", title):
        raise DomainError("invalid_public_target", {"provider": "wikipedia_pageviews"})
    return f"{language}:{title[0].upper()}{title[1:]}"


def _wikipedia_rows(target: str, start: date, end: date) -> list[tuple[date, int]]:
    language, title = target.split(":", 1)
    data = fetch_json(
        "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
        f"{language}.wikipedia/all-access/user/{quote(title, safe='')}/daily/"
        f"{start:%Y%m%d}00/{end:%Y%m%d}00"
    )
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise _invalid_data()
    rows = []
    for item in items:
        stamp = item.get("timestamp") if isinstance(item, dict) else None
        if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{8}00", stamp):
            raise _invalid_data()
        day = _day(f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}")
        rows.append((day, _count(item.get("views"))))
    return rows


def _unique_devices_target(target: str) -> str:
    match = re.fullmatch(
        rf"\s*({_WIKIPEDIA_LANGUAGE})\s*", target, re.ASCII | re.IGNORECASE
    )
    if not match:
        raise DomainError("invalid_public_target", {"provider": "unique_devices"})
    return match.group(1).lower()


def _unique_devices_rows(target: str, start: date, end: date) -> list[tuple[date, int]]:
    if start > end:
        return []
    data = fetch_json(
        "https://wikimedia.org/api/rest_v1/metrics/unique-devices/"
        f"{target}.wikipedia.org/all-sites/daily/{start:%Y%m%d}/{end:%Y%m%d}"
    )
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise _invalid_data()
    rows = []
    for item in items:
        stamp = item.get("timestamp") if isinstance(item, dict) else None
        if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{8}", stamp):
            raise _invalid_data()
        day = _day(stamp)
        devices = _count(item.get("devices"))
        if start <= day <= end:
            rows.append((day, devices))
    return rows


def _packagist_rows(target: str, start: date, end: date) -> list[tuple[date, int]]:
    # Packagist's own range ends two days ago. Asking for a later day would return
    # a zero for a count it has not published.
    if start >= end:
        return []
    return packagist_rows(fetch_json(packagist_url(target, start)), target, start, end)


@dataclass(frozen=True)
class _Provider:
    unit: str
    earliest: date
    normalize: Callable[[str], str]
    # Sequence, not list: providers without outages return plain counts.
    rows: Callable[[str, date, date], Sequence[tuple[date, int | None]]]
    notes: tuple[str, ...]
    default_start: bool = True


_PROVIDERS = {
    "npm_downloads": _Provider(
        "downloads",
        date(2015, 1, 10),
        _npm_target,
        _npm_rows,
        (
            "npm counts every registry download, including automated installs.",
            "A zero on a day when npm's registry-wide total is also zero was a "
            "counter outage; it stays missing.",
        ),
    ),
    "pypi_downloads": _Provider(
        "downloads",
        date(2015, 1, 1),
        _pypi_target,
        _pypi_rows,
        (
            "PyPI downloads exclude mirrors and cover only pypistats.org's recent "
            "window of about 180 days; each refresh drops its oldest days.",
        ),
        default_start=False,
    ),
    "wikipedia_pageviews": _Provider(
        "pageviews",
        date(2015, 7, 1),
        _wikipedia_target,
        _wikipedia_rows,
        (
            "Wikipedia pageviews count human readers across web and apps; days "
            "the provider omits stay missing.",
        ),
    ),
    "unique_devices": _Provider(
        "devices",
        date(2015, 12, 17),
        _unique_devices_target,
        _unique_devices_rows,
        (
            "Wikimedia estimates unique devices across a Wikipedia edition. "
            "The count can differ from the number of people because one reader "
            "can use several devices. Days the provider omits stay missing.",
        ),
    ),
    "packagist_downloads": _Provider(
        "downloads",
        date(2012, 4, 13),
        packagist_target,
        _packagist_rows,
        (
            "Packagist counts package installs reported by Composer, including "
            "automated ones.",
            "Packagist reports a zero for every day without a count, so an outage "
            "cannot be told from a day with no installs. Zeros before the first "
            "counted day in the requested range are dropped.",
        ),
    ),
}


def _mapping(provider: str, target: str) -> dict[str, Any]:
    return {
        "event_time": "date",
        "available_at": {"column": "date", "delay": _DELAY},
        "value": "value",
        "series_id": {"constant": f"{provider}/{target}"},
        "revision": {"constant": "published"},
        "unit": {"constant": _PROVIDERS[provider].unit},
        "frequency": {"constant": "1d"},
        "timezone": {"constant": "UTC"},
        "calendar": {"constant": "gregorian"},
        "missing_values": {"constant": [_MISSING]},
    }


def _location(provider: str, target: str, start: date | None) -> str:
    return json.dumps(
        {
            "provider": provider,
            "target": target,
            "start": None if start is None else start.isoformat(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def public_source_spec(request: PublicSourceRequest) -> SourceSpec:
    """Build the only spec the core accepts for one named public series."""
    request = PublicSourceRequest.model_validate(request.model_dump())
    provider = _PROVIDERS[request.provider]
    target = provider.normalize(request.target)
    start = request.start
    if start is None and provider.default_start:
        start = _today() - timedelta(days=_DEFAULT_HISTORY_DAYS)
    if start is not None:
        if start > _today():
            raise DomainError("invalid_public_target", {"reason": "future_start"})
        start = max(start, provider.earliest)
    return SourceSpec(
        source_id=request.source_id,
        kind="public",
        location=_location(request.provider, target, start),
        mapping=_mapping(request.provider, target),
        refresh_seconds=request.refresh_seconds,
    )


def _parse(spec: SourceSpec) -> tuple[str, str, date | None]:
    """Accept only a spec that public_source_spec could have produced."""
    try:
        location = json.loads(spec.location)
        provider, target = location["provider"], location["target"]
        start = None if location["start"] is None else _day(location["start"])
        if (
            set(location) != {"provider", "target", "start"}
            or provider not in _PROVIDERS
            or _PROVIDERS[provider].normalize(target) != target
            or spec.location != _location(provider, target, start)
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, DomainError):
        raise DomainError(
            "source_unavailable", {"reason": "invalid_location"}
        ) from None
    if spec.secret_ref is not None or spec.mapping != _mapping(provider, target):
        raise DomainError("invalid_source_mapping", {"reason": "public_mapping_fixed"})
    return provider, target, start


def load_public_series(
    spec: SourceSpec, *, limit: int | None = None
) -> tuple[dict[str, Any], ...]:
    """Fetch complete UTC days up to yesterday as {"date", "value"} rows."""
    provider, target, start = _parse(spec)
    end = _today() - timedelta(days=1)
    first = start if start is not None else _PROVIDERS[provider].earliest
    values: dict[date, int | None] = {}
    for day, value in _PROVIDERS[provider].rows(target, first, end):
        if values.setdefault(day, value) != value:
            raise _invalid_data()
    rows = tuple(
        {"date": day.isoformat(), "value": _MISSING if value is None else value}
        for day, value in sorted(values.items())
    )
    return rows if limit is None else rows[:limit]


def public_assumptions(spec: SourceSpec) -> tuple[str, ...]:
    if spec.kind != "public":
        return ()
    provider, _, _ = _parse(spec)
    return (*_COMMON, *_PROVIDERS[provider].notes)
