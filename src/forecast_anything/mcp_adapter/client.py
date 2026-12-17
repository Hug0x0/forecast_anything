"""Authenticated, bounded HTTP delegation to fixed local runtime routes."""

from __future__ import annotations

import asyncio
import json
import re
from math import isfinite
from urllib.parse import quote

import httpx

from .config import McpConfig

_MAX_BYTES = 1024 * 1024
_TIMEOUT_SECONDS = 15.0
_SEGMENT = r"(?!\.{1,2}(?:/|$))(?:[A-Za-z0-9_.~-]|%[0-9A-Fa-f]{2})+"
_ROUTES = {
    "GET": re.compile(
        rf"/v1/(?:capabilities|workspace|sources|events|inbox|source-subscriptions|webhook-subscriptions(?:/{_SEGMENT}/deliveries)?|"
        rf"(?:jobs|candidates|runs|graphs|evaluations)/{_SEGMENT}|"
        rf"snapshots/{_SEGMENT}(?:/(?:summary|series))?|"
        rf"resource-identities/(?:run|question|report)/{_SEGMENT}|"
        rf"questions(?:/{_SEGMENT}(?:/(?:references|presentation|revisions(?:/{_SEGMENT})?))?)?|"
        rf"operations(?:/{_SEGMENT})?|"
        rf"(?:backtests|reports)/{_SEGMENT}(?:/(?:origins|presentation|forecasts))?|"
        rf"comparisons/{_SEGMENT}|"
        rf"watches(?:/{_SEGMENT}(?:/(?:history|changes))?)?|"
        rf"sources/{_SEGMENT}/profile|runs/{_SEGMENT}/(?:evaluations|presentation))"
    ),
    "POST": re.compile(
        rf"/v1/(?:sources|sources/csv-preview|sources/csv-confirm|sources/public|sources/public-preview|jobs|watches|questions|sources/{_SEGMENT}/refresh|"
        rf"questions/{_SEGMENT}/(?:revisions|references)|webhook-subscriptions|"
        rf"operations|operations/{_SEGMENT}/(?:submit|resume))"
    ),
    "PUT": re.compile(rf"/v1/source-subscriptions/{_SEGMENT}"),
    "PATCH": re.compile(
        rf"/v1/(?:watches|questions|operations|webhook-subscriptions)/{_SEGMENT}"
    ),
}
_STATUS_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "validation_error",
}


class CoreRequestError(Exception):
    """Stable public failure code plus allow-listed, identifier-shaped details.

    Upstream messages, paths and data values are never retained: only the keys
    in _DETAIL_KEYS survive, and only values shaped like short identifiers.
    """

    def __init__(self, code: str, details: dict | None = None):
        self.code = code
        self.details = details or {}
        super().__init__(code)


_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
# Keys that name what failed (fields, roles, nodes, series) so an assistant can
# correct its request. Values are kept only when they look like identifiers.
_DETAIL_KEYS = frozenset(
    {
        "unresolved",
        "field",
        "fields",
        "role",
        "required",
        "series_id",
        "node_id",
        "frequency",
        "provider",
        "row",
        "column",
        "minimum",
        "maximum",
        "reason",
        "options",
        "sheets",
    }
)


def _safe_value(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and abs(value) < 10**12:
        return value
    if isinstance(value, str) and _IDENTIFIER.fullmatch(value):
        return value
    if isinstance(value, list) and len(value) <= 32:
        if any(isinstance(item, (list, dict)) for item in value):
            return None
        items = [_safe_value(item) for item in value]
        if all(item is not None for item in items):
            return items
    return None


def _sheet_names(value):
    """Short printable sheet names, so the user can say which one to read."""
    if not isinstance(value, list) or len(value) > 32:
        return None
    names = [
        item
        for item in value
        # Excel itself allows at most 31 characters.
        if isinstance(item, str) and 0 < len(item) <= 31 and item.isprintable()
    ]
    return names or None


def public_error(body: bytes, fallback: str) -> CoreRequestError:
    """Turn a bounded core DomainError body into a sanitized public error."""
    try:
        parsed = json.loads(body)
        code = parsed.get("code")
        details = parsed.get("details") or {}
        if not isinstance(code, str) or not _CODE.fullmatch(code):
            raise ValueError
        if not isinstance(details, dict):
            details = {}
    except (ValueError, AttributeError, RecursionError):
        return CoreRequestError(fallback)
    safe = {}
    for key, value in details.items():
        if key in _DETAIL_KEYS:
            cleaned = _sheet_names(value) if key == "sheets" else _safe_value(value)
            if cleaned is not None:
                safe[key] = cleaned
    return CoreRequestError(code, safe)


def encode_identifier(value: str) -> str:
    """Encode exactly one identifier, including percent signs and dot segments."""
    if (
        not isinstance(value, str)
        or not value
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise CoreRequestError("invalid_request")
    try:
        if value in {".", ".."}:
            return "%2E" * len(value)
        return quote(value, safe="")
    except (ValueError, UnicodeError):
        raise CoreRequestError("invalid_request") from None


def _serialize_body(body: dict | None) -> bytes | None:
    if body is None:
        return None
    if not isinstance(body, dict):
        raise CoreRequestError("invalid_request")
    encoded = bytearray()
    try:
        encoder = json.JSONEncoder(
            ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )
        for chunk in encoder.iterencode(body):
            part = chunk.encode("utf-8")
            if len(encoded) + len(part) > _MAX_BYTES:
                raise CoreRequestError("request_too_large")
            encoded.extend(part)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise CoreRequestError("invalid_request") from None
    return bytes(encoded)


def _reject_nonfinite(value: str):
    raise ValueError


def _finite_float(value: str) -> float:
    number = float(value)
    if not isfinite(number):
        raise ValueError
    return number


class CoreClient:
    """One attempt per request; accepted mutations use caller-owned replay keys."""

    def __init__(
        self, config: McpConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ):
        self._client = httpx.AsyncClient(
            base_url=config.api_url,
            headers={
                "Authorization": f"Bearer {config.workspace_token}",
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            },
            timeout=httpx.Timeout(_TIMEOUT_SECONDS),
            trust_env=False,
            follow_redirects=False,
            transport=transport,
        )

    async def __aenter__(self) -> CoreClient:
        await self._client.__aenter__()
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self._client.__aexit__(exc_type, exc_value, traceback)

    async def request(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        params: dict | None = None,
    ) -> dict | list:
        route = _ROUTES.get(method)
        if route is None or not isinstance(path, str) or not route.fullmatch(path):
            raise CoreRequestError("invalid_request")
        if params is not None and not isinstance(params, dict):
            raise CoreRequestError("invalid_request")
        content = _serialize_body(body)
        try:
            async with asyncio.timeout(_TIMEOUT_SECONDS):
                async with self._client.stream(
                    method,
                    path,
                    content=content,
                    headers={"Content-Type": "application/json"} if content else None,
                    params=params,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        fallback = _STATUS_CODES.get(
                            response.status_code, "upstream_error"
                        )
                        error_body = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=4096):
                            error_body.extend(chunk)
                            if len(error_body) > 4096:
                                raise CoreRequestError(fallback)
                        raise public_error(bytes(error_body), fallback)
                    # Refuse compression rather than allocate an unbounded decoded
                    # chunk before counting it. The local API serves identity JSON.
                    if (
                        response.headers.get("Content-Encoding", "identity")
                        != "identity"
                    ):
                        raise CoreRequestError("invalid_response")
                    length = response.headers.get("Content-Length")
                    if length is not None:
                        try:
                            size = int(length)
                        except ValueError:
                            raise CoreRequestError("invalid_response") from None
                        if size < 0:
                            raise CoreRequestError("invalid_response")
                        if size > _MAX_BYTES:
                            raise CoreRequestError("response_too_large")
                    payload = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                        if len(payload) + len(chunk) > _MAX_BYTES:
                            raise CoreRequestError("response_too_large")
                        payload.extend(chunk)
        except (httpx.HTTPError, TimeoutError):
            raise CoreRequestError("network_error") from None
        try:
            result = json.loads(
                payload, parse_constant=_reject_nonfinite, parse_float=_finite_float
            )
        except (ValueError, UnicodeError, RecursionError):
            raise CoreRequestError("invalid_response") from None
        if not isinstance(result, (dict, list)):
            raise CoreRequestError("invalid_response")
        return result
