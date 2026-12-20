"""Excel workbooks give the rows a CSV would, or a clear refusal."""

import io
import re
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from openpyxl import Workbook

from forecast_anything.backtesting.planning import BACKTEST_SOURCE_KINDS
from forecast_anything.connectors import excel
from forecast_anything.connectors.excel import parse_excel_rows
from forecast_anything.contracts import DomainError, SourceSpec
from forecast_anything.mcp_adapter import csv_folders
from forecast_anything.mcp_adapter.client import public_error
from forecast_anything.sources import capture, profiling
from forecast_anything.sources.profiling import ingest_source
from forecast_anything.sources.reading import FILE_KINDS

AS_OF = datetime(2026, 12, 1, tzinfo=UTC)


def workbook(rows=(), *, title="Sales", edit=None) -> bytes:
    book = Workbook()
    book.active.title = title
    for row in rows:
        book.active.append(row)
    if edit:
        edit(book)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def fails(data, code, mapping=None, **details):
    with pytest.raises(DomainError) as error:
        parse_excel_rows(data, mapping or {})
    assert error.value.code == code
    assert error.value.details == details


def spec(path, kind="excel", **mapping):
    constants = {
        "revision": "1",
        "series_id": "shop",
        "unit": "units",
        "frequency": "1d",
        "timezone": "Europe/Rome",
        "calendar": "gregorian",
        "missing_values": [""],
    }
    return SourceSpec(
        source_id="shop",
        kind=kind,
        location=str(path),
        refresh_seconds=3600,
        mapping={
            "event_time": "Day",
            "available_at": {"column": "Day", "delay": "20h"},
            "value": "Sold",
            **{key: {"constant": value} for key, value in constants.items()},
            **mapping,
        },
    )


def test_cells_become_the_text_a_csv_would_hold():
    def edit(book):
        book.active["B2"].number_format = "yyyy-mm-dd hh:mm"
        book.active["E2"].number_format = "0%"

    rows = [
        ["Day", "Hour", "Sold", "Price", "Share", "Open", "Note"],
        [date(2026, 1, 1), datetime(2026, 1, 1), 12, 9.5, 0.5, True, " x "],
        [date(2026, 1, 2), datetime(2026, 1, 1, 13, 30), 3.0, None, 1, False, "  "],
    ]
    assert parse_excel_rows(workbook(rows, edit=edit), {}) == (
        {
            "Day": "2026-01-01",
            "Hour": "2026-01-01T00:00:00",
            "Sold": "12",
            "Price": "9.5",
            "Share": "0.5",
            "Open": "TRUE",
            "Note": " x ",
        },
        {
            "Day": "2026-01-02",
            "Hour": "2026-01-01T13:30:00",
            "Sold": "3",
            "Price": "",
            "Share": "1",
            "Open": "FALSE",
            "Note": "",
        },
    )


def test_several_sheets_are_never_guessed():
    def edit(book):
        book.create_sheet("Costs 2026").append(["Day", "Sold"])
        book.create_sheet("Empty")
        hidden = book.create_sheet("Hidden")
        hidden.append(["x"])
        hidden.sheet_state = "hidden"

    data = workbook([["Day", "Sold"], ["2026-01-01", 1]], edit=edit)
    fails(data, "source_sheet_required", sheets=["Sales", "Costs 2026"])
    fails(
        data,
        "source_sheet_not_found",
        {"sheet": {"constant": "Sale"}},
        sheets=["Sales", "Costs 2026", "Empty"],
    )
    assert len(parse_excel_rows(data, {"sheet": {"constant": "Sales"}})) == 1


def test_empty_and_hidden_sheets_do_not_ask_a_question():
    def edit(book):
        book.create_sheet("Sheet2")
        hidden = book.create_sheet("Lists")
        hidden.append(["x"])
        hidden.sheet_state = "hidden"

    data = workbook([["Day", "Sold"], ["2026-01-01", 1]], edit=edit)
    assert parse_excel_rows(data, {}) == ({"Day": "2026-01-01", "Sold": "1"},)


def test_a_title_above_the_table_needs_the_header_row():
    data = workbook([["Sales report"], [], ["Day", "Sold"], ["2026-01-01", 1], [], []])
    fails(data, "invalid_source_row", row=3)
    rows = parse_excel_rows(data, {"header_row": {"constant": 3}})
    assert rows == ({"Day": "2026-01-01", "Sold": "1"},)
    fails(
        data,
        "invalid_source_data",
        {"header_row": {"constant": 2}},
        reason="invalid_excel_header",
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("sheet", "Sales"),
        ("sheet", {"constant": ""}),
        ("sheet", {"constant": 1}),
        ("header_row", {"constant": 0}),
        ("header_row", {"constant": -1}),
        ("header_row", {"constant": True}),
        ("header_row", {"constant": "3"}),
    ],
)
def test_options_must_be_well_formed(key, value):
    data = workbook([["Day", "Sold"], ["2026-01-01", 1]])
    fails(data, "invalid_source_mapping", {key: value}, reason=f"invalid_{key}")


def test_headers_must_name_every_filled_column_once():
    fails(workbook(), "invalid_source_data", reason="invalid_excel_header")
    fails(
        workbook([["Day", "Day "], ["2026-01-01", 1]]),
        "invalid_source_data",
        reason="invalid_excel_header",
    )
    fails(workbook([["Day", None, "Sold"], ["a", "b", 1]]), "invalid_source_row", row=2)
    spaced = workbook([["Day", None, "Sold"], ["a", None, 1]])
    assert parse_excel_rows(spaced, {}) == ({"Day": "a", "Sold": "1"},)


def test_a_formula_without_a_saved_result_is_not_an_empty_cell():
    data = workbook([["Day", "Sold"], ["2026-01-01", 1], ["2026-01-02", "=1+1"]])
    fails(data, "invalid_source_row", row=3, reason="formula_without_saved_result")
    whole_row = workbook([["Day", "Sold"], ["=A9", "=1+1"], ["2026-01-02", 2]])
    fails(whole_row, "invalid_source_row", row=2, reason="formula_without_saved_result")


def with_saved_results(data, *results):
    """Give each formula, in order, the result that Excel would have saved."""
    source, target = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(target, "w") as archive:
        for name in source.namelist():
            content = source.read(name).decode()
            if name.endswith("sheet1.xml"):
                for kind, value in results:
                    content, changed = re.subn(
                        r'(<c r="\w+")(><f>[^<]*</f>)<v ?/>',
                        rf'\1 t="{kind}"\2<v>{value}</v>',
                        content,
                        count=1,
                    )
                    assert changed == 1
            archive.writestr(name, content)
    return target.getvalue()


def test_saved_formula_results_are_read_and_an_empty_text_is_an_empty_cell():
    data = workbook(
        [
            ["Day", "Sold"],
            ["2026-01-01", "=1+1"],
            ["2026-01-02", '=IF(A9="","",1)'],
            [None, '=IF(A4="","",1)'],
            ["2026-01-03", "=NA()"],
        ]
    )
    data = with_saved_results(data, ("n", "2"), ("str", ""), ("str", ""), ("e", "#N/A"))
    assert parse_excel_rows(data, {}) == (
        {"Day": "2026-01-01", "Sold": "2"},
        {"Day": "2026-01-02", "Sold": ""},
        {"Day": "2026-01-03", "Sold": "#N/A"},
    )


@pytest.mark.parametrize(
    ("number_format", "text"),
    [
        ("dd/mm/yyyy", "2026-03-27"),
        ("[$-410]dddd d mmmm yyyy;@", "2026-03-27"),
        ('d "th" mmmm yyyy', "2026-03-27"),
        (r"yyyy\-mm\-dd\ \h", "2026-03-27"),
        ("dd/mm/yyyy hh:mm", "2026-03-27T00:00:00"),
        ("yyyy-mm-dd H:mm:ss", "2026-03-27T00:00:00"),
    ],
)
def test_only_a_time_code_makes_midnight_a_time(number_format, text):
    def edit(book):
        book.active["A2"].number_format = number_format

    data = workbook([["Day"], [datetime(2026, 3, 27)]], edit=edit)
    assert parse_excel_rows(data, {}) == ({"Day": text},)


def test_a_duration_is_the_number_of_days_excel_stores():
    def edit(book):
        book.active["A2"].number_format = "[h]:mm"

    data = workbook([["Hours"], [timedelta(hours=36)]], edit=edit)
    assert parse_excel_rows(data, {}) == ({"Hours": "1.5"},)


def test_unreadable_files_are_refused_with_the_reason(monkeypatch):
    old = bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 64
    fails(old, "source_unavailable", reason="excel_old_format_or_password")
    fails(b"Day,Sold\n", "source_unavailable", reason="excel_read_failed")
    broken = workbook([["Day"], ["x"]])[:-40]
    fails(broken, "source_unavailable", reason="excel_read_failed")
    other_zip = io.BytesIO()
    with zipfile.ZipFile(other_zip, "w") as archive:
        archive.writestr("a.txt", "x")
    fails(other_zip.getvalue(), "source_unavailable", reason="excel_read_failed")


def test_expanded_size_and_columns_are_bounded(monkeypatch):
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b"0" * 2_000_000)
    monkeypatch.setattr(excel, "_MAX_EXPANDED_BYTES", 1_000_000)
    assert len(bomb.getvalue()) < 10_000
    fails(bomb.getvalue(), "source_too_large")
    wide = workbook([[f"c{i}" for i in range(501)]])
    fails(wide, "source_too_large", max_columns=500)


def test_the_limit_stops_early_and_still_checks_formulas():
    rows = [["Day", "Sold"], *([f"d{i}", i + 1] for i in range(50)), ["late", "=1"]]
    assert len(parse_excel_rows(workbook(rows), {}, limit=5)) == 5


def test_excel_and_csv_give_the_same_observations(tmp_path):
    start = date(2026, 3, 20)  # Crosses the change to summer time in Rome.
    days = [start + timedelta(days=i) for i in range(20)]
    values = [None if i == 4 else i + 0.5 for i in range(20)]
    (tmp_path / "shop.xlsx").write_bytes(
        workbook([["Day", "Sold"], *zip(days, values, strict=True)])
    )
    (tmp_path / "shop.csv").write_text(
        "Day,Sold\n"
        + "".join(
            f"{d},{'' if v is None else v}\n" for d, v in zip(days, values, strict=True)
        )
    )
    from_excel = ingest_source(spec(tmp_path / "shop.xlsx"), AS_OF)
    from_csv = ingest_source(spec(tmp_path / "shop.csv", "csv"), AS_OF)
    assert from_excel.observations == from_csv.observations
    assert len(from_excel.observations) == 20


def test_guided_capture_binds_the_workbook_bytes(tmp_path):
    path = tmp_path / "shop.xlsx"
    rows = [["Day", "Sold"], [date(2026, 1, 1), 1], [date(2026, 1, 2), 2]]
    path.write_bytes(workbook(rows))
    preview = profiling.preview_csv(spec(path), AS_OF)
    assert preview.profile.unresolved == ()
    _, snapshot, _ = capture.capture_confirmed_csv(
        spec(path), preview.proposal_version, AS_OF
    )
    assert f"excel_content_sha256={preview.content_digest}" in snapshot.assumptions
    path.write_bytes(workbook([*rows, [date(2026, 1, 3), 3]]))
    with pytest.raises(DomainError, match="source_content_changed"):
        capture.capture_confirmed_csv(spec(path), preview.proposal_version, AS_OF)


def test_a_workbook_sent_as_csv_says_what_to_change(tmp_path):
    path = tmp_path / "shop.xlsx"
    path.write_bytes(workbook([["Day", "Sold"]]))
    with pytest.raises(DomainError) as error:
        profiling.preview_csv(spec(path, "csv"), AS_OF)
    assert error.value.details == {"reason": "excel_file_needs_kind_excel"}


def test_the_assistant_sees_workbooks_but_not_excel_lock_files(tmp_path):
    for name in ("a.xlsx", "b.XLSM", "~$a.xlsx", "old.xls"):
        (tmp_path / name).write_bytes(b"")
    assert csv_folders.folders([tmp_path])[0]["files"] == ["a.xlsx", "b.XLSM"]


def test_sheet_names_reach_the_assistant_only_when_short_and_printable():
    body = (
        '{"code": "source_sheet_required", "details": '
        '{"sheets": ["Vendite 2026", "Caffè", "bad\\nname", "%s"]}}' % ("x" * 32)
    )
    error = public_error(body.encode(), "fallback")
    assert error.code == "source_sheet_required"
    assert error.details == {"sheets": ["Vendite 2026", "Caffè"]}


def test_every_file_kind_can_be_backtested():
    assert FILE_KINDS <= BACKTEST_SOURCE_KINDS
