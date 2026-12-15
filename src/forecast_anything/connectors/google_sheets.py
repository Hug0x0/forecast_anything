"""Read a keyless Excel export of a public Google Sheets tab."""

from __future__ import annotations

import re
from http.client import HTTPException, HTTPMessage
from typing import IO
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    OpenerDirector,
    ProxyHandler,
    Request,
    build_opener,
)

from ..contracts import DomainError, SourceSpec
from .excel import parse_excel_rows
from .http_json import sanitize_rows, sensitive_key

_LOCATION = re.compile(r"([A-Za-z0-9_-]{1,128})/(0|[1-9][0-9]{0,9})")
_CDN_HOST = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+googleusercontent\.com"
)
_SIGN_IN = re.compile(r"https://accounts\.google\.com(?::443)?(?:/|\?|$)", re.I)
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_REDIRECTS = {301, 302, 303, 307, 308}
_MAX_BYTES = 5 * 1024 * 1024
_TIMEOUT = 10


class _NoAutomaticRedirect(HTTPRedirectHandler):
    # Let HTTPError retain the untouched Location, then validate one hop ourselves.
    def http_error_302(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage
    ) -> None:
        return None

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _export_url(location: str) -> str:
    match = _LOCATION.fullmatch(location)
    if match is None or int(match[2]) > 2_147_483_647:
        raise DomainError("source_unavailable", {"reason": "invalid_sheets_location"})
    query = urlencode({"format": "xlsx", "gid": match[2]})
    return f"https://docs.google.com/spreadsheets/d/{match[1]}/export?{query}"


def _allowed_redirect(url: str) -> bool:
    if not url or len(url) > 8192 or "#" in url or "\\" in url:
        return False
    if any(not 33 <= ord(char) <= 126 for char in url):
        return False
    try:
        target = urlsplit(url)
        host = target.hostname or ""
        return (
            target.scheme == "https"
            and len(host) <= 253
            and _CDN_HOST.fullmatch(host) is not None
            and target.netloc.lower() in (host, f"{host}:443")
            and not any(
                sensitive_key(key) or key.lower() in {"key", "auth"}
                for key, _ in parse_qsl(target.query, max_num_fields=256)
            )
        )
    except ValueError:
        return False


def _http_failure(status: int) -> DomainError:
    if 300 <= status < 400:
        reason = "unsafe_redirect"
    elif status == 400:
        reason = "sheets_invalid_export_or_tab"
    elif status in {401, 403, 404}:
        reason = "sheets_access_denied_or_missing"
    else:
        reason = "sheets_http_error"
    return DomainError("source_unavailable", {"reason": reason, "status": status})


def _declared_length(headers: HTTPMessage) -> int | None:
    values = headers.get_all("Content-Length", [])
    if not values:
        return None
    length = values[0].strip(" \t")
    if (
        len(values) != 1
        or headers.get_all("Transfer-Encoding")
        or re.fullmatch(r"[0-9]+", length) is None
    ):
        raise DomainError(
            "source_unavailable", {"reason": "invalid_sheets_content_length"}
        )
    # Reject huge lengths without asking int() to parse an unbounded value.
    digits = length.lstrip("0") or "0"
    maximum = str(_MAX_BYTES)
    if (len(digits), digits) > (len(maximum), maximum):
        raise DomainError("source_unavailable", {"reason": "response_too_large"})
    return int(digits)


def _read(opener: OpenerDirector, url: str, *, allow_redirect: bool) -> bytes | str:
    try:
        # The URL is fixed HTTPS or an HTTPS CDN target checked before this call.
        request = Request(url, headers={"Accept": _XLSX}, method="GET")  # noqa: S310
        with opener.open(request, timeout=_TIMEOUT) as response:
            if response.status != 200:
                raise DomainError(
                    "source_unavailable",
                    {"reason": "unexpected_sheets_status", "status": response.status},
                )
            if response.headers.get_content_type() not in {
                _XLSX,
                "application/octet-stream",
            }:
                raise DomainError(
                    "source_unavailable", {"reason": "unexpected_sheets_response"}
                )
            declared_length = _declared_length(response.headers)
            payload = response.read(_MAX_BYTES + 1)
    except HTTPError as error:
        status = error.code
        locations = (
            error.headers.get_all("Location") if error.headers is not None else None
        )
        error.close()
        if (
            allow_redirect
            and status in _REDIRECTS
            and locations
            and len(locations) == 1
        ):
            target = locations[0]
            if _allowed_redirect(target):
                return target
            if _SIGN_IN.match(target):
                raise DomainError(
                    "source_unavailable", {"reason": "sheets_access_denied_or_missing"}
                ) from None
        raise _http_failure(status) from None
    except (URLError, OSError, HTTPException, ValueError):
        raise DomainError(
            "source_unavailable", {"reason": "sheets_read_failed"}
        ) from None
    if len(payload) > _MAX_BYTES:
        raise DomainError("source_unavailable", {"reason": "response_too_large"})
    # A bounded HTTPResponse.read() can return short on premature EOF.
    if declared_length is not None and len(payload) != declared_length:
        raise DomainError(
            "source_unavailable", {"reason": "sheets_incomplete_response"}
        )
    if not payload.startswith(b"PK\x03\x04"):
        raise DomainError(
            "source_unavailable", {"reason": "unexpected_sheets_response"}
        )
    return payload


def load_google_sheets(
    spec: SourceSpec, *, limit: int | None
) -> tuple[dict[str, str], ...]:
    if spec.secret_ref is not None:
        raise DomainError(
            "source_unavailable", {"reason": "sheets_credentials_unsupported"}
        )
    url = _export_url(spec.location)
    # Disable ambient proxy credentials as well as automatic redirects.
    opener = build_opener(ProxyHandler({}), _NoAutomaticRedirect())
    response = _read(opener, url, allow_redirect=True)
    if isinstance(response, str):
        response = _read(opener, response, allow_redirect=False)
    if isinstance(response, str):
        raise DomainError("source_unavailable", {"reason": "unsafe_redirect"})
    # The gid is for the export request. It is neither an XLSX sheet name nor
    # an ordinal. Do not let a mapping select a different sheet as a fallback.
    mapping = {key: value for key, value in spec.mapping.items() if key != "sheet"}
    try:
        rows = parse_excel_rows(response, mapping)
    except DomainError as error:
        if error.code != "source_sheet_required":
            raise
        raise DomainError(
            "source_unavailable", {"reason": "sheets_export_has_several_tabs"}
        ) from None
    return sanitize_rows(rows, mapping=spec.mapping, limit=limit)
