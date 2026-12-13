"""The v4 cross-check must prove the imported cell value, not just its display."""

from datetime import date, datetime

import pytest
from google_sheets_fixtures import (
    COLUMNS,
    REVISIONS,
    _assert_error,
    _csv,
    _resolver,
    _Response,
    _spec,
)
from google_sheets_fixtures import sheets as sheets

from forecast_anything.contracts import DomainError
from forecast_anything.sources.profiling import ingest_source

CUTOFF = datetime.fromisoformat("2026-12-04T11:59:59Z")
NOON = datetime.fromisoformat("2026-12-04T12:00:00Z")
SERIAL_DAY = (date(2026, 12, 4) - date(1899, 12, 30)).days


def _set_cell(sheets, row, col, exported, effective):
    cells = sheets.grid["sheets"][0]["data"][0]["rowData"][row + 1]["values"]
    cells[col] = {"effectiveValue": effective, "formattedValue": exported}
    table = [list(record) for record in REVISIONS]
    table[row][col] = exported
    sheets.csv = _csv((COLUMNS, *table))


def _expect_refusal_before_freeze():
    try:
        snapshot = ingest_source(_spec(), CUTOFF, secret_resolver=_resolver)
    except DomainError as error:
        assert error.code == "invalid_source_data"
        assert error.details == {"reason": "sheets_lossy_cell"}
    else:
        pytest.fail(
            f"Accepted historical values: {[o.value for o in snapshot.observations]}"
        )


def test_rounded_quantity_cannot_be_imported(sheets):
    _set_cell(sheets, 0, 3, "12", {"numberValue": 12.49})
    _expect_refusal_before_freeze()


def test_native_noon_cannot_be_observed_early_as_a_calendar_day(sheets):
    _set_cell(sheets, 2, 2, "2026-12-04", {"numberValue": SERIAL_DAY + 0.5})
    _expect_refusal_before_freeze()


@pytest.mark.parametrize(
    ("row", "col", "exported", "effective"),
    [
        (2, 2, "20261204", {"numberValue": 20261204}),
        (2, 2, "2026-12-04", {"numberValue": SERIAL_DAY - 1}),
        (2, 2, "2026-12-04", {"stringValue": "2026-12-04T12:00:00Z"}),
        (2, 2, "2026-12-04T12:00:00Z", {"numberValue": SERIAL_DAY + 0.5}),
        (0, 3, "2026-12-04", {"numberValue": SERIAL_DAY}),
        (0, 3, "0", {"boolValue": False}),
        (0, 3, "12,49", {"numberValue": 12.49}),
        (0, 3, "12.490000000000000001", {"numberValue": 12.49}),
    ],
)
def test_unverifiable_cell_display_is_refused(sheets, row, col, exported, effective):
    _set_cell(sheets, row, col, exported, effective)
    _assert_error("invalid_source_data", "sheets_lossy_cell")


def test_lossless_decimal_and_explicit_iso_timestamp_pass(sheets):
    _set_cell(sheets, 0, 3, "12.490", {"numberValue": 12.49})
    for instant, expected in ((CUTOFF, [12.49, 15]), (NOON, [13, 15])):
        snapshot = ingest_source(_spec(), instant, secret_resolver=_resolver)
        assert [o.value for o in snapshot.observations] == expected


def test_native_whole_day_retains_existing_calendar_day_semantics(sheets):
    _set_cell(sheets, 0, 0, "2026-12-01", {"numberValue": SERIAL_DAY - 3})
    snapshot = ingest_source(_spec(), CUTOFF, secret_resolver=_resolver)
    assert snapshot.observations[0].event_time == datetime.fromisoformat(
        "2026-12-01T00:00:00Z"
    )
    assert [o.value for o in snapshot.observations] == [12, 15]


def test_grid_json_keeps_fraction_below_binary_float_precision(sheets, monkeypatch):
    _set_cell(sheets, 2, 2, "2026-12-04", {"numberValue": SERIAL_DAY})
    saved_open = sheets.open
    key = f'"numberValue": {SERIAL_DAY}'.encode()

    def fractional_grid(redirects, request, timeout):
        response = saved_open(redirects, request, timeout)
        if "&ranges=" not in request.full_url:
            return response
        with response:
            body = response.getvalue()
        assert body.count(key) == 1
        return _Response(
            body.replace(key, key + b".00000000000001"), "application/json"
        )

    monkeypatch.setattr(sheets, "open", fractional_grid)
    _expect_refusal_before_freeze()


def test_delayed_availability_cannot_interpret_a_number_as_an_iso_date(sheets):
    _set_cell(sheets, 2, 2, "20261204", {"numberValue": 20261204})
    spec = _spec(
        mapping={
            **_spec().mapping,
            "available_at": {"column": "published_at", "delay": "1d"},
        },
    )
    _assert_error("invalid_source_data", "sheets_lossy_cell", spec)
