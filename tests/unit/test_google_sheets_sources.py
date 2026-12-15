"""Synthetic public Sheets export, tested through urllib's real response handlers."""

import io
from datetime import datetime
from email.message import Message
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPHandler, HTTPSHandler, build_opener

import pytest
from openpyxl import Workbook
from source_fixtures import MAPPING

from forecast_anything.connectors import google_sheets
from forecast_anything.contracts import DomainError, SourceSpec
from forecast_anything.sources.profiling import ingest_source, inspect_source

SHEET_ID = "fictional-sheet_3"
GID = 42
CDN = "https://doc-fixture.sheets.googleusercontent.com/export/job?format=xlsx"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADER = ("event_date", "edition", "published_at", "orders", "notes")
REVISIONS = (
    (
        "2026-12-01",
        1,
        "2026-12-02T00:00:00Z",
        123.456789012345,
        'Polska, "żółć"\nnext line',
    ),
    ("2026-12-02", 1, "2026-12-03T00:00:00Z", 15, "001"),
    ("2026-12-01", 2, "2026-12-04T12:00:00Z", 13, ""),
)


def _xlsx(rows=REVISIONS, *, title=False, second_tab=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Orders"
    if title:
        sheet.append(("Quarterly orders",))
    sheet.append(HEADER)
    for row in rows:
        sheet.append(row)
    sheet.cell(3 if title else 2, 4).number_format = "0.00"
    if second_tab:
        decoy = book.create_sheet("Decoy")
        decoy.append(("event_date", "orders"))
        decoy.append(("2026-12-01", 9999))
    with io.BytesIO() as output:
        book.save(output)
        book.close()
        return output.getvalue()


def _spec(**options):
    return SourceSpec(
        **{
            "source_id": "orders",
            "kind": "google_sheets",
            "location": f"{SHEET_ID}/{GID}",
            "mapping": {
                **MAPPING,
                "event_time": "event_date",
                "available_at": "published_at",
                "value": "orders",
            },
            "refresh_seconds": 60,
            **options,
        }
    )


class _Reply(io.BytesIO):
    def __init__(self, url, body, status, fields):
        super().__init__(body)
        self.url = url
        self.code = self.status = status
        self.msg = "synthetic response"
        self.headers = Message()
        for key, value in fields.items():
            self.headers[key] = value

    def info(self):
        return self.headers

    def read(self, size=-1):
        assert self.status == 200, "redirect and error bodies must not be read"
        assert size == google_sheets._MAX_BYTES + 1
        return super().read(size)


class _NoPlainHTTP(HTTPHandler):
    def http_open(self, request):
        pytest.fail("The connector attempted plain HTTP")


class _Export(HTTPSHandler):
    def __init__(self):
        super().__init__()
        self.gid = GID
        self.calls = []
        self.replies = []
        self.xlsx(_xlsx())

    def xlsx(self, data, *, status=200, content_type=XLSX):
        self.replies = [(status, {"Content-Type": content_type}, data)]

    def redirect(self, target, status=302):
        self.replies.insert(
            0,
            (
                status,
                {"Location": target, "Set-Cookie": "test-cookie=secret"},
                b"redirect body",
            ),
        )

    def https_open(self, request):
        self.calls.append(request)
        assert request.get_method() == "GET"
        assert request.timeout == 10
        assert request.get_header("Accept") == XLSX
        assert {key.lower() for key, _ in request.header_items()} <= {
            "accept",
            "host",
            "user-agent",
            "connection",
        }
        if len(self.calls) == 1:
            url = urlsplit(request.full_url)
            assert url.netloc == "docs.google.com"
            assert url.path == f"/spreadsheets/d/{SHEET_ID}/export"
            assert parse_qs(url.query) == {"format": ["xlsx"], "gid": [str(self.gid)]}
        assert self.replies, "unexpected extra HTTPS request"
        status, fields, data = self.replies.pop(0)
        return _Reply(request.full_url, data, status, fields)


@pytest.fixture
def export(monkeypatch):
    handler = _Export()
    monkeypatch.setattr(
        google_sheets,
        "build_opener",
        lambda *handlers: build_opener(_NoPlainHTTP(), handler, *handlers),
    )
    return handler


def _error(reason, spec=None):
    with pytest.raises(DomainError) as error:
        inspect_source(spec or _spec())
    assert error.value.code == "source_unavailable"
    assert error.value.details["reason"] == reason
    assert not any(
        text in error.value.model_dump_json()
        for text in ("fictional-sheet", "secret", "googleusercontent")
    )
    return error.value


def test_keyless_direct_export_preserves_exact_cells_and_mixed_types(export):
    visible = google_sheets.load_google_sheets(_spec(), limit=None)
    assert [item["notes"] for item in visible] == [REVISIONS[0][-1], "001", ""]
    assert [item["orders"] for item in visible] == ["123.456789012345", "15", "13"]
    assert len(export.calls) == 1


def test_profile_reads_public_xlsx_without_resolver(export):
    profile = inspect_source(_spec())
    assert profile.unresolved == ()
    assert profile.fields["notes"].data_type == "mixed"
    assert [row["orders"] for row in profile.sample_rows] == [123.456789012345, 15, 13]


def test_explicit_zero_tab_is_sent_to_export(export):
    export.gid = 0
    assert inspect_source(_spec(location=f"{SHEET_ID}/0")).unresolved == ()
    assert len(export.calls) == 1


def test_one_https_cdn_hop_uses_anonymous_headers_only(export):
    export.redirect(CDN, status=307)
    assert inspect_source(_spec()).unresolved == ()
    assert [req.full_url for req in export.calls][1:] == [CDN]
    assert all(
        not {key.lower() for key, _ in req.header_items()}
        & {"authorization", "cookie", "x-goog-api-key", "referer"}
        for req in export.calls
    )


@pytest.mark.parametrize(
    "target",
    [
        "http://doc-fixture.googleusercontent.com/export",
        "https://googleusercontent.com/export",
        "https://notgoogleusercontent.com/export",
        "https://doc-fixture.googleusercontent.com.example.invalid/export",
        "https://example.invalid/export",
        "https://user@doc-fixture.googleusercontent.com/export",
        "https://doc-fixture.googleusercontent.com@example.invalid/export",
        "https://doc-fixture.googleusercontent.com:8443/export",
        "https://doc-fixture.googleusercontent.com./export",
        "https://bad_label.googleusercontent.com/export",
        "https://doc-fixture.googleusercontent.com/export#data",
        "https://doc-fixture.googleusercontent.com/export?api_key=secret",
        "https://doc-fixture.googleusercontent.com/export?key=secret",
        "https://doc-fixture.googleusercontent.com/export?%74oken=secret",
        "https://doc-fixture.googleusercontent.com/back\\slash",
        "//doc-fixture.googleusercontent.com/export",
        "/export",
    ],
)
def test_other_redirect_targets_never_receive_a_request(export, target):
    export.redirect(target)
    _error("unsafe_redirect")
    assert len(export.calls) == 1


def test_second_redirect_is_refused_even_if_destination_is_allowed(export):
    export.redirect(CDN, status=302)
    export.redirect(CDN + "&first=1", status=302)
    _error("unsafe_redirect")
    assert len(export.calls) == 2


@pytest.mark.parametrize("through_cdn", [False, True])
@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (400, "sheets_invalid_export_or_tab"),
        (401, "sheets_access_denied_or_missing"),
        (403, "sheets_access_denied_or_missing"),
        (404, "sheets_access_denied_or_missing"),
        (202, "unexpected_sheets_status"),
        (206, "unexpected_sheets_status"),
    ],
)
def test_export_and_cdn_require_a_complete_success(export, through_cdn, status, reason):
    export.xlsx(b"not read", status=status)
    if through_cdn:
        export.redirect(CDN)
    assert _error(reason).details["status"] == status
    assert len(export.calls) == (2 if through_cdn else 1)


@pytest.mark.parametrize("via_cdn", [False, True])
@pytest.mark.parametrize("content_type", ["text/html", XLSX])
def test_login_html_with_200_status_is_rejected(export, via_cdn, content_type):
    export.xlsx(
        b"\xef\xbb\xbf \n<!DOCTYPE html>\n<form>Sign in</form>",
        content_type=content_type,
    )
    if via_cdn:
        export.redirect(CDN)
    _error("unexpected_sheets_response")


def test_export_is_bounded(export):
    export.xlsx(b"X" * (google_sheets._MAX_BYTES + 1))
    _error("response_too_large")


@pytest.mark.parametrize(
    "location",
    [
        "https://example.invalid/42",
        "sheet",
        "sheet/",
        "sheet/-1",
        "sheet/0042",
        "sheet/2147483648",
        "sheet/42?key=secret",
        "sheet/42#tab",
        "sheet/name",
        "a/b/1",
        "../42",
    ],
)
def test_only_strict_spreadsheet_and_decimal_gid_are_accepted(export, location):
    _error("invalid_sheets_location", _spec(location=location))
    assert not export.calls


def test_secret_reference_is_rejected_before_resolver_or_network(export):
    def no_resolver(*args):
        pytest.fail("a Sheets export must not resolve application credentials")

    with pytest.raises(DomainError) as error:
        inspect_source(_spec(secret_ref="fixture-secret"), secret_resolver=no_resolver)
    assert error.value.details == {"reason": "sheets_credentials_unsupported"}
    assert not export.calls
    assert "fixture-secret" not in error.value.model_dump_json()


def test_explicit_publication_timestamp_keeps_late_correction_out(export):
    results = (
        ("2026-12-01T23:59:59Z", []),
        ("2026-12-02T00:00:00Z", [123.456789012345]),
        ("2026-12-03T00:00:00Z", [123.456789012345, 15]),
        ("2026-12-04T11:59:59Z", [123.456789012345, 15]),
        ("2026-12-04T12:00:00Z", [13, 15]),
    )
    for instant, expected in results:
        export.xlsx(_xlsx())
        snap = ingest_source(_spec(), datetime.fromisoformat(instant))
        assert [obs.value for obs in snap.observations] == expected


def test_declared_delay_reuses_the_csv_time_mapping(export):
    export.xlsx(_xlsx(REVISIONS[:2]))
    mapping = {
        **_spec().mapping,
        "available_at": {"column": "event_date", "delay": "1d"},
    }
    snap = ingest_source(
        _spec(mapping=mapping), datetime.fromisoformat("2026-12-02T00:00:00Z")
    )
    assert [obs.value for obs in snap.observations] == [123.456789012345]


def test_empty_value_is_missing_only_when_declared(export):
    export.xlsx(_xlsx(((*REVISIONS[0][:3], "", ""),)))
    snap = ingest_source(_spec(), datetime.fromisoformat("2026-12-02T00:00:00Z"))
    assert snap.observations[0].value is None


def test_mixed_quantity_text_remains_visible_and_invalid_quantity_is_structured(export):
    rows = (REVISIONS[0], (*REVISIONS[1][:3], "pending quantity", ""))
    export.xlsx(_xlsx(rows))
    profile = inspect_source(_spec())
    assert profile.fields["orders"].data_type == "mixed"
    assert profile.sample_rows[1]["orders"] == "pending quantity"
    export.xlsx(_xlsx(rows))
    with pytest.raises(DomainError) as error:
        ingest_source(_spec(), datetime.fromisoformat("2026-12-03T00:00:00Z"))
    assert (
        error.value.code == "invalid_source_row"
        and error.value.details["field"] == "value"
    )
    assert "pending quantity" not in error.value.model_dump_json()


def test_title_above_table_uses_explicit_header_row(export):
    export.xlsx(_xlsx(title=True))
    spec = _spec()
    spec.mapping["header_row"] = {"constant": 2}
    assert inspect_source(spec).sample_rows[0]["orders"] == 123.456789012345


def test_report_rows_with_unnamed_columns_are_rejected(export):
    export.xlsx(_xlsx(title=True))
    with pytest.raises(DomainError) as error:
        inspect_source(_spec())
    assert error.value.code == "invalid_source_row"
    assert error.value.details == {"row": 2}


def test_multi_tab_response_cannot_use_a_sheet_name_to_override_gid(export):
    export.xlsx(_xlsx(second_tab=True))
    spec = _spec()
    spec.mapping["sheet"] = {"constant": "Decoy"}
    _error("sheets_export_has_several_tabs", spec)
    assert len(export.calls) == 1


def test_malformed_workbook_is_rejected(export):
    export.xlsx(b"PK\x03\x04not an XLSX archive")
    _error("excel_read_failed")


def test_proxy_credentials_are_disabled_for_both_hops(export, monkeypatch):
    monkeypatch.setenv("https_proxy", "http://fixture:secret@proxy.invalid:8080")
    export.redirect(CDN)
    assert inspect_source(_spec()).unresolved == ()
    assert len(export.calls) == 2


def test_sign_in_redirect_is_not_followed(export):
    export.redirect("https://accounts.google.com/ServiceLogin")
    _error("sheets_access_denied_or_missing")
    assert len(export.calls) == 1


def test_invalid_workbook_row_after_preview_sample_is_not_hidden(export):
    export.xlsx(_xlsx([REVISIONS[0]] * 100 + [(*REVISIONS[0], "unexpected")]))
    with pytest.raises(DomainError) as error:
        inspect_source(_spec())
    assert error.value.code == "invalid_source_row"
    assert error.value.details == {"row": 102}
