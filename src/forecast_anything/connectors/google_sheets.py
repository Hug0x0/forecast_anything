"""Read a public Sheets tab only after independently checking its identity and cells."""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from http.client import HTTPException, HTTPMessage
from typing import IO, Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..contracts import DomainError, SourceSpec
from .csv import parse_csv_table
from .google_sheets_grid import tab_title, verify_grid
from .http_json import SecretResolver, _reject_mapping_credentials, sanitize_rows

_LOCATION = re.compile(r"([A-Za-z0-9_-]{1,128})/(0|[1-9][0-9]{0,9})")
_API_KEY = re.compile(r"[A-Za-z0-9_-]{1,256}")
_MAX_BYTES = 5 * 1024 * 1024
_TIMEOUT = 10
_PROPERTIES = "properties(sheetId,title,hidden,sheetType)"
_METADATA_FIELDS = f"spreadsheetId,sheets({_PROPERTIES})"
_GRID_FIELDS = (
    f"spreadsheetId,sheets({_PROPERTIES},"
    "data(startRow,startColumn,rowData(values(formattedValue,effectiveValue))))"
)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        raise DomainError("source_unavailable", {"reason": "unsafe_redirect"})


def _location(location: str) -> tuple[str, int]:
    match = _LOCATION.fullmatch(location)
    if match is None or int(match[2]) > 2_147_483_647:
        raise DomainError("source_unavailable", {"reason": "invalid_sheets_location"})
    return match[1], int(match[2])


def _credential(spec: SourceSpec, resolver: SecretResolver | None) -> tuple[str, str]:
    if resolver is None or spec.secret_ref is None:
        raise DomainError("source_unavailable", {"reason": "credentials_unavailable"})
    try:
        key = resolver(spec.source_id, spec.secret_ref)
        if not isinstance(key, str) or not _API_KEY.fullmatch(key):
            raise ValueError
    except Exception:
        raise DomainError(
            "source_unavailable", {"reason": "credentials_unavailable"}
        ) from None
    return spec.secret_ref, key


def _read(request: Request, expected_type: str) -> bytes:
    try:
        with build_opener(_NoRedirect()).open(request, timeout=_TIMEOUT) as response:
            if response.status != 200:
                raise DomainError(
                    "source_unavailable",
                    {"reason": "unexpected_sheets_status", "status": response.status},
                )
            if response.headers.get_content_type() != expected_type:
                raise DomainError(
                    "source_unavailable", {"reason": "unexpected_sheets_response"}
                )
            payload = response.read(_MAX_BYTES + 1)
    except HTTPError as error:
        status = error.code
        error.close()
        if 300 <= status < 400:
            reason = "unsafe_redirect"
        elif status in {401, 403, 404}:
            reason = "sheets_access_denied_or_missing"
        else:
            reason = "sheets_http_error"
        raise DomainError(
            "source_unavailable", {"reason": reason, "status": status}
        ) from None
    except (URLError, OSError, HTTPException, ValueError):
        raise DomainError(
            "source_unavailable", {"reason": "sheets_read_failed"}
        ) from None
    if len(payload) > _MAX_BYTES:
        raise DomainError("source_unavailable", {"reason": "response_too_large"})
    return payload


def _read_api(
    spreadsheet_id: str, key: str, fields: str, *, tab: str | None = None
) -> Any:
    params = {"fields": fields}
    if tab is not None:
        # An explicitly quoted A1 sheet title cannot be interpreted as a named
        # range. Double embedded apostrophes before percent-encoding the query.
        quoted = tab.replace("'", "''")
        params["ranges"] = f"'{quoted}'"
    try:
        query = urlencode(params, quote_via=quote)
    except UnicodeError:
        raise DomainError(
            "source_unavailable", {"reason": "invalid_sheets_api_response"}
        ) from None
    request = Request(
        f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}?{query}",
        headers={"Accept": "application/json", "X-Goog-Api-Key": key},
        method="GET",
    )
    payload = _read(request, "application/json")
    try:
        return json.loads(payload, parse_float=Decimal)
    except (ValueError, InvalidOperation, RecursionError):
        raise DomainError(
            "source_unavailable", {"reason": "invalid_sheets_api_response"}
        ) from None


def load_google_sheets(
    spec: SourceSpec, *, limit: int | None, secret_resolver: SecretResolver | None
) -> tuple[dict[str, Any], ...]:
    spreadsheet_id, gid = _location(spec.location)
    secrets = _credential(spec, secret_resolver)
    _, key = secrets
    if any(secret in spec.location or secret in spec.source_id for secret in secrets):
        raise DomainError("source_unavailable", {"reason": "credentials_in_location"})
    _reject_mapping_credentials(spec.mapping, secrets)
    metadata = _read_api(spreadsheet_id, key, _METADATA_FIELDS)
    title = tab_title(metadata, spreadsheet_id, gid)
    if any(secret in title for secret in secrets):
        raise DomainError("source_unavailable", {"reason": "credentials_in_location"})

    query = urlencode({"tqx": "out:csv", "gid": gid, "headers": 1})
    request = Request(
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq?{query}",
        headers={"Accept": "text/csv"},
        method="GET",
    )
    headers, rows = parse_csv_table(_read(request, "text/csv"))
    data = _read_api(spreadsheet_id, key, _GRID_FIELDS, tab=title)
    verify_grid(data, spreadsheet_id, gid, title, headers, rows, mapping=spec.mapping)
    # Verify the entire table before applying the profile sample limit.
    return sanitize_rows(rows, secrets, mapping=spec.mapping, limit=limit)
