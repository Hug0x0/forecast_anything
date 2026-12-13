"""Synthetic Google Sheets fixtures shared by connector tests."""

import csv
import io
import json
from email.message import Message
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from source_fixtures import MAPPING

from forecast_anything.connectors import google_sheets
from forecast_anything.contracts import DomainError, SourceSpec
from forecast_anything.sources.profiling import inspect_source

SPREADSHEET = "fictional-sheet_3"
GID = 42
TITLE = "Owner's orders"
KEY = "fictional-key-for-tests"
REF = "vault/sheets"
COLUMNS = ("event_date", "edition", "published_at", "orders")
REVISIONS = (
    ("2026-12-01", 1, "2026-12-02T00:00:00Z", 12),
    ("2026-12-02", 1, "2026-12-03T00:00:00Z", 15),
    ("2026-12-01", 2, "2026-12-04T12:00:00Z", 13),
)


def _csv(rows):
    text = io.StringIO(newline="")
    csv.writer(text).writerows(rows)
    return text.getvalue().encode()


def _cell(value):
    if value is None:
        return {}
    if type(value) is bool:
        return {
            "formattedValue": str(value).upper(),
            "effectiveValue": {"boolValue": value},
        }
    kind = "numberValue" if type(value) is int else "stringValue"
    return {"formattedValue": str(value), "effectiveValue": {kind: value}}


def _tab(gid=GID, title=TITLE, **properties):
    return {
        "properties": {
            "sheetId": gid,
            "title": title,
            "sheetType": "GRID",
            **properties,
        }
    }


def _envelope(*sheets):
    return {"spreadsheetId": SPREADSHEET, "sheets": list(sheets)}


def _grid(rows=(COLUMNS, *REVISIONS), *, gid=GID, **offsets):
    tab = _tab(gid)
    tab["data"] = [
        {"rowData": [{"values": [_cell(v) for v in row]} for row in rows], **offsets}
    ]
    return _envelope(tab)


def _spec(**updates):
    return SourceSpec(
        **{
            "source_id": "orders",
            "kind": "google_sheets",
            "location": f"{SPREADSHEET}/{GID}",
            "secret_ref": REF,
            "mapping": {
                **MAPPING,
                "event_time": "event_date",
                "available_at": "published_at",
                "value": "orders",
            },
            "refresh_seconds": 60,
            **updates,
        }
    )


def _resolver(source_id, secret_ref):
    assert (source_id, secret_ref) == ("orders", REF)
    return KEY


class _Response(io.BytesIO):
    def __init__(self, body, content_type, *, status=200):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def read(self, size=-1):
        assert size == google_sheets._MAX_BYTES + 1
        return super().read(size)


class _SheetsFixture:
    def __init__(self):
        self.gid = GID
        self.metadata = _envelope(_tab(0, "Wrong default"), _tab())
        self.grid = _grid()
        self.csv = _csv((COLUMNS, *REVISIONS))
        self.csv_type = "text/csv; charset=utf-8"
        self.fail_request = None
        self.failed_status = None
        self.requests = []

    def build_opener(self, redirects):
        class Opener:
            def open(_, request, *, timeout):
                return self.open(redirects, request, timeout)

        return Opener()

    def open(self, redirects, request, timeout):
        self.requests.append(request)
        assert request.get_method() == "GET"
        assert timeout == 10
        url = urlsplit(request.full_url)
        query = parse_qs(url.query, strict_parsing=True)
        credentials = {k.lower(): v for k, v in request.header_items()}
        assert url.scheme == "https" and url.username is None and url.password is None
        assert KEY not in request.full_url and REF not in request.full_url
        assert "authorization" not in credentials
        if url.netloc == "docs.google.com":
            assert url.path == f"/spreadsheets/d/{SPREADSHEET}/gviz/tq"
            assert query == {
                "tqx": ["out:csv"],
                "gid": [str(self.gid)],
                "headers": ["1"],
            }
            assert "x-goog-api-key" not in credentials
            kind, content, content_type = "csv", self.csv, self.csv_type
        else:
            assert url.netloc == "sheets.googleapis.com"
            assert url.path == f"/v4/spreadsheets/{SPREADSHEET}"
            assert credentials["x-goog-api-key"] == KEY
            assert "key" not in query
            kind = "grid" if "ranges" in query else "metadata"
            if kind == "grid":
                assert query["ranges"] == ["'Owner''s orders'"]
                assert "ranges=%27Owner%27%27s%20orders%27" in request.full_url
                assert (
                    "rowData(values(formattedValue,effectiveValue))"
                    in query["fields"][0]
                )
            else:
                assert "rowData" not in query["fields"][0]
            assert (
                "spreadsheetId" in query["fields"][0]
                and "sheetId" in query["fields"][0]
            )
            content, content_type = (
                json.dumps(getattr(self, kind)).encode(),
                "application/json",
            )
        if self.fail_request == kind:
            if 200 <= self.failed_status < 300:
                return _Response(content, content_type, status=self.failed_status)
            if self.failed_status == 302:
                return redirects.redirect_request(
                    request,
                    io.BytesIO(),
                    302,
                    "",
                    Message(),
                    "https://docs.google.com/other",
                )
            raise HTTPError(
                request.full_url,
                self.failed_status,
                KEY,
                Message(),
                io.BytesIO(KEY.encode()),
            )
        return _Response(content, content_type)


@pytest.fixture
def sheets(monkeypatch):
    fixture = _SheetsFixture()
    monkeypatch.setattr(google_sheets, "build_opener", fixture.build_opener)
    return fixture


def _inspect():
    return inspect_source(_spec(), secret_resolver=_resolver)


def _assert_error(code, reason, spec=None, resolver=_resolver):
    with pytest.raises(DomainError) as error:
        inspect_source(spec or _spec(), secret_resolver=resolver)
    assert (error.value.code, error.value.details["reason"]) == (code, reason)
    assert all(
        s not in error.value.model_dump_json() for s in (KEY, REF, TITLE, SPREADSHEET)
    )
