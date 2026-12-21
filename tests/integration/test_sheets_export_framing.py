"""Offline Sheets body-framing checks through urllib and the source API."""

import io
from http.client import HTTPResponse
from urllib.request import HTTPSHandler, build_opener

import pytest
from api_fixtures import setup, source
from openpyxl import Workbook

from forecast_anything.connectors import google_sheets

_ORIGIN = (
    "https://docs.google.com/spreadsheets/d/fictional-sheet/export?format=xlsx&gid=42"
)
_CDN = "https://doc-fixture.sheets.googleusercontent.com/export?format=xlsx"


def _xlsx():
    book = Workbook()
    book.active.append(("time", "value"))
    book.active.append(("2026-10-21", 12))
    with io.BytesIO() as output:
        book.save(output)
        book.close()
        return output.getvalue()


_COMPLETE = _xlsx()
_XLSX_HEADER = (
    b"Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_TRUNCATED = _COMPLETE[:-1]


class _BytesSocket:
    def __init__(self, message):
        self.message = message

    def makefile(self, mode):
        assert mode == "rb"
        return io.BytesIO(self.message)


def _reply(status, headers, body=b""):
    response = HTTPResponse(
        _BytesSocket(b"\r\n".join([b"HTTP/1.1 " + status, *headers, b"", body]))
    )
    response.begin()
    response.code = response.status
    return response


def _exports(monkeypatch, headers, body, *, redirect=False):
    calls = []

    class FixtureHTTPS(HTTPSHandler):
        def https_open(self, request):
            calls.append(request.full_url)
            if redirect and request.full_url == _ORIGIN:
                return _reply(b"302 Found", [b"Location: " + _CDN.encode("ascii")])
            assert request.full_url == (_CDN if redirect else _ORIGIN)
            return _reply(b"200 OK", [_XLSX_HEADER, *headers], body)

    monkeypatch.setattr(
        google_sheets,
        "build_opener",
        lambda *handlers: build_opener(FixtureHTTPS(), *handlers),
    )
    return calls


@pytest.mark.parametrize("redirect", [False, True], ids=["direct", "one-hop"])
def test_short_declared_export_does_not_change_catalog(tmp_path, monkeypatch, redirect):
    calls = _exports(
        monkeypatch,
        [f"Content-Length: {len(_COMPLETE)}".encode("ascii")],
        _TRUNCATED,
        redirect=redirect,
    )
    _, _, client = setup(tmp_path)
    original_spec = source(tmp_path)
    assert client.post("/v1/sources", json=original_spec).status_code == 201
    catalog = client.get("/v1/sources").json()
    original = client.get("/v1/sources/sales/configuration").json()
    for source_id in ("new-sheet", "sales"):
        response = client.post(
            "/v1/sources",
            json={
                **original_spec,
                "source_id": source_id,
                "kind": "google_sheets",
                "location": "fictional-sheet/42",
            },
        )
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "source_unavailable"
        assert response.json()["details"]["reason"] == "sheets_incomplete_response"
        assert "fictional-sheet" not in response.text
        assert client.get("/v1/sources").json() == catalog
        assert client.get("/v1/sources/sales/configuration").json() == original
    assert client.get("/v1/sources/new-sheet/configuration").status_code == 404
    assert calls == ([_ORIGIN, _CDN] if redirect else [_ORIGIN]) * 2


@pytest.mark.parametrize(
    ("headers", "body", "reason"),
    [
        ([b"Content-Length: +1"], _COMPLETE, "invalid_sheets_content_length"),
        ([b"Content-Length: -1"], _COMPLETE, "invalid_sheets_content_length"),
        ([b"Content-Length:"], _COMPLETE, "invalid_sheets_content_length"),
        ([b"Content-Length: 24, 24"], _COMPLETE, "invalid_sheets_content_length"),
        (
            [b"Content-Length: 24", b"Content-Length: 24"],
            _COMPLETE,
            "invalid_sheets_content_length",
        ),
        (
            [b"Content-Length: 24", b"Transfer-Encoding: chunked"],
            _COMPLETE,
            "invalid_sheets_content_length",
        ),
        ([b"Content-Length: 65"], _COMPLETE, "response_too_large"),
        ([b"Content-Length: " + b"9" * 4400], _COMPLETE, "response_too_large"),
        ([], b"x" * 65, "response_too_large"),
    ],
)
def test_anonymous_export_rejects_invalid_framing(
    tmp_path, monkeypatch, headers, body, reason
):
    _exports(monkeypatch, headers, body)
    monkeypatch.setattr(google_sheets, "_MAX_BYTES", 64)
    _, _, client = setup(tmp_path)
    response = client.post(
        "/v1/sources/preview",
        json={
            **source(tmp_path),
            "kind": "google_sheets",
            "location": "fictional-sheet/42",
        },
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "source_unavailable"
    assert response.json()["details"]["reason"] == reason


@pytest.mark.parametrize(
    ("headers", "body"),
    [
        ([f"Content-Length: 00{len(_COMPLETE)} ".encode("ascii")], _COMPLETE),
        ([], _COMPLETE),
        (
            [b"Transfer-Encoding: chunked"],
            f"{len(_COMPLETE):x}\r\n".encode("ascii") + _COMPLETE + b"\r\n0\r\n\r\n",
        ),
    ],
    ids=["exact", "missing", "chunked"],
)
def test_anonymous_export_preserves_complete_quantity(
    tmp_path, monkeypatch, headers, body
):
    _exports(monkeypatch, headers, body)
    _, _, client = setup(tmp_path)
    response = client.post(
        "/v1/sources",
        json={
            **source(tmp_path),
            "kind": "google_sheets",
            "location": "fictional-sheet/42",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["profile"]["sample_rows"][0]["value"] == 12
