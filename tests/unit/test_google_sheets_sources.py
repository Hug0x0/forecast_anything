"""Offline connector behavior at the production urllib request boundary."""

from copy import deepcopy
from datetime import datetime

import pytest
from google_sheets_fixtures import (
    COLUMNS,
    GID,
    KEY,
    REF,
    REVISIONS,
    SPREADSHEET,
    _assert_error,
    _cell,
    _csv,
    _envelope,
    _grid,
    _inspect,
    _resolver,
    _spec,
    _tab,
)
from google_sheets_fixtures import sheets as sheets

from forecast_anything.connectors import google_sheets
from forecast_anything.contracts import DomainError
from forecast_anything.sources.profiling import ingest_source, inspect_source


def test_inspect_and_ingest_published_revisions(sheets):
    profile = _inspect()
    assert profile.unresolved == ()
    assert [row["orders"] for row in profile.sample_rows] == [12, 15, 13]
    assert len(sheets.requests) == 3
    for instant, expected in (
        ("2026-12-01T23:59:59Z", []),
        ("2026-12-02T00:00:00Z", [12]),
        ("2026-12-03T00:00:00Z", [12, 15]),
        ("2026-12-04T11:59:59Z", [12, 15]),
        ("2026-12-04T12:00:00Z", [13, 15]),
    ):
        snapshot = ingest_source(
            _spec(), datetime.fromisoformat(instant), secret_resolver=_resolver
        )
        assert [o.value for o in snapshot.observations] == expected
        assert any("retained revision rows" in item for item in snapshot.assumptions)


def test_declared_release_delay_controls_availability(sheets):
    sheets.csv = _csv((COLUMNS, *REVISIONS[:2]))
    sheets.grid = _grid((COLUMNS, *REVISIONS[:2]), startRow=0, startColumn=0)
    spec = _spec(
        mapping={
            **_spec().mapping,
            "available_at": {"column": "event_date", "delay": "1d"},
        }
    )
    snapshot = ingest_source(
        spec, datetime.fromisoformat("2026-12-02T00:00:00Z"), secret_resolver=_resolver
    )
    assert [o.value for o in snapshot.observations] == [12]


def test_invalid_gid_cannot_read_successful_default_csv(sheets):
    sheets.metadata = _envelope(_tab(0, "Default"))
    _assert_error("source_unavailable", "sheets_tab_missing")
    assert len(sheets.requests) == 1


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("duplicate", "sheets_tab_ambiguous"),
        ("hidden", "sheets_tab_not_visible_grid"),
        ("nongrid", "sheets_tab_not_visible_grid"),
        ("other_spreadsheet", "sheets_identity_mismatch"),
    ],
)
def test_unverified_metadata_fails_before_csv(sheets, failure, reason):
    tabs = {
        "duplicate": _envelope(_tab(), _tab(GID, "Duplicate")),
        "hidden": _envelope(_tab(hidden=True)),
        "nongrid": _envelope(_tab(sheetType="OBJECT")),
        "other_spreadsheet": {**_envelope(_tab()), "spreadsheetId": "other"},
    }
    sheets.metadata = tabs[failure]
    _assert_error("source_unavailable", reason)
    assert len(sheets.requests) == 1


@pytest.mark.parametrize("field", ["spreadsheetId", "sheetId", "title"])
def test_grid_must_repeat_verified_identity(sheets, field):
    if field == "spreadsheetId":
        sheets.grid[field] = "other"
    else:
        sheets.grid["sheets"][0]["properties"][field] = (
            0 if field == "sheetId" else "Renamed"
        )
    _assert_error("source_unavailable", "sheets_identity_mismatch")


@pytest.mark.parametrize(
    "fault",
    ["lost_cell", "lost_row", "reordered", "wrong_header", "after_profile_limit"],
)
def test_csv_must_match_authoritative_grid_even_past_sample(sheets, fault):
    # Visualization CSV can turn a minority text cell into a blank value.
    raw = (*REVISIONS[:2], (*REVISIONS[2][:-1], "pending"))
    if fault == "after_profile_limit":
        raw = (*([REVISIONS[0]] * 100), raw[-1])
    sheets.grid = _grid((COLUMNS, *raw))
    exports = {
        "lost_cell": (COLUMNS, *raw[:-1], (*raw[-1][:-1], "")),
        "lost_row": (COLUMNS, *raw[:-1]),
        "reordered": (COLUMNS, raw[1], raw[0], raw[2]) if len(raw) == 3 else (),
        "wrong_header": (("wrong", *COLUMNS[1:]), *raw),
        "after_profile_limit": (COLUMNS, *raw[:-1], (*raw[-1][:-1], "")),
    }
    sheets.csv = _csv(exports[fault])
    _assert_error("invalid_source_data", "sheets_csv_grid_mismatch")


def test_real_blank_false_zero_multiline_and_unicode_are_preserved(sheets):
    header = (*COLUMNS, "checked", "note")
    rows = (
        header,
        (*REVISIONS[0][:-1], 0, False, 'नमस्ते "box"\nrow two'),
        (*REVISIONS[1], None),
    )
    # A trailing v4 cell can be omitted. CSV still includes both empty fields.
    sheets.grid = _grid(rows)
    sheets.csv = _csv(
        (rows[0], (*REVISIONS[0][:-1], 0, "FALSE", rows[1][-1]), (*rows[2], ""))
    )
    profile = _inspect()
    assert profile.sample_rows[0]["orders"] == 0
    assert profile.sample_rows[0]["checked"] == "FALSE"
    assert profile.sample_rows[0]["note"] == rows[1][-1]
    assert profile.sample_rows[1]["checked"] == profile.sample_rows[1]["note"] == ""


@pytest.mark.parametrize(
    "bad", ["offset", "missing_format", "multiple_grids", "extra_cell"]
)
def test_uncertain_grid_rejected(sheets, bad):
    tab = sheets.grid["sheets"][0]
    data = tab["data"][0]
    if bad == "offset":
        data["startColumn"] = 1
    elif bad == "missing_format":
        del data["rowData"][1]["values"][-1]["formattedValue"]
    elif bad == "multiple_grids":
        tab["data"].append(deepcopy(data))
    else:
        data["rowData"][1]["values"].append(_cell("out of CSV range"))
    _assert_error("invalid_source_data", "invalid_sheets_grid")


@pytest.mark.parametrize("target", ["metadata", "csv", "grid"])
def test_redirect_denied_on_both_hosts_and_all_reads(sheets, target):
    sheets.fail_request, sheets.failed_status = target, 302
    _assert_error("source_unavailable", "unsafe_redirect")
    assert len(sheets.requests) == ("metadata", "csv", "grid").index(target) + 1


@pytest.mark.parametrize("status", [401, 403, 404])
def test_unshared_or_unavailable_sheet_has_structured_error(sheets, status):
    sheets.fail_request, sheets.failed_status = "metadata", status
    _assert_error("source_unavailable", "sheets_access_denied_or_missing")


def test_unshared_html_is_not_parsed_as_csv(sheets):
    sheets.csv_type = "text/html"
    sheets.csv = f"<html>{KEY}</html>".encode()
    _assert_error("source_unavailable", "unexpected_sheets_response")
    assert len(sheets.requests) == 2


def test_response_size_is_bounded(sheets):
    sheets.csv = b"a" * (google_sheets._MAX_BYTES + 1)
    _assert_error("source_unavailable", "response_too_large")
    assert len(sheets.requests) == 2


@pytest.mark.parametrize(
    "location",
    [
        "https://elsewhere.test/x",
        "sheet/-1",
        "sheet/42?key=hello",
        "sheet/2147483648",
        "sheet/0042",
    ],
)
def test_location_validates_before_resolving_or_fetching(sheets, location):
    def no_resolver(*_args):
        pytest.fail("invalid location reached secret resolver")

    _assert_error(
        "source_unavailable",
        "invalid_sheets_location",
        _spec(location=location),
        no_resolver,
    )
    assert not sheets.requests


def test_key_required_and_never_accepted_in_location_or_mapping(sheets):
    _assert_error("source_unavailable", "credentials_unavailable", resolver=None)
    _assert_error(
        "source_unavailable", "credentials_in_location", _spec(location=f"{KEY}/{GID}")
    )
    _assert_error(
        "invalid_source_mapping", "credential_in_mapping", _spec(mapping={"note": KEY})
    )
    assert not sheets.requests


def test_profile_redacts_key_and_reference_in_cells(sheets):
    header = (*COLUMNS, "note")
    raw = (header, (*REVISIONS[0], KEY), (*REVISIONS[1], REF))
    sheets.grid = _grid(raw)
    sheets.csv = _csv(raw)
    result = _inspect()
    assert [row["note"] for row in result.sample_rows] == ["[redacted]", "[redacted]"]
    assert KEY not in result.model_dump_json() and REF not in result.model_dump_json()


def test_malformed_tab_title_cannot_form_a_range_request(sheets):
    sheets.metadata = _envelope(_tab(GID, "\ud800"))
    _assert_error("source_unavailable", "invalid_sheets_api_response")
    assert len(sheets.requests) == 2


@pytest.mark.parametrize("status", [202, 206])
@pytest.mark.parametrize("target", ["metadata", "csv", "grid"])
def test_non_200_success_responses_are_rejected_without_parsing(sheets, target, status):
    sheets.fail_request, sheets.failed_status = target, status
    with pytest.raises(DomainError) as error:
        _inspect()
    assert error.value.code == "source_unavailable"
    assert error.value.details == {
        "reason": "unexpected_sheets_status",
        "status": status,
    }
    assert len(sheets.requests) == ("metadata", "csv", "grid").index(target) + 1


def test_explicit_zero_gid_passes_with_verified_grid(sheets):
    sheets.gid = 0
    sheets.metadata = _envelope(_tab(0), _tab(42, "Other"))
    sheets.grid = _grid(gid=0)
    spec = _spec(location=f"{SPREADSHEET}/0")
    profile = inspect_source(spec, secret_resolver=_resolver)
    assert profile.unresolved == ()
    assert [row["orders"] for row in profile.sample_rows] == [12, 15, 13]
    assert len(sheets.requests) == 3


@pytest.mark.parametrize("target", ["metadata", "grid"])
def test_zero_gid_is_not_inferred_from_missing_sheet_id(sheets, target):
    sheets.gid = 0
    sheets.metadata = _envelope(_tab(0), _tab(42, "Other"))
    sheets.grid = _grid(gid=0)
    del getattr(sheets, target)["sheets"][0]["properties"]["sheetId"]
    _assert_error(
        "invalid_source_data", "invalid_sheets_grid", _spec(location=f"{SPREADSHEET}/0")
    )
    assert len(sheets.requests) == (1 if target == "metadata" else 3)
