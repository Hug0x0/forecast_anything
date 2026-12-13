"""Excel worksheets as the same text rows a CSV file gives.

Cells become text, so mappings, missing-value markers and snapshots work as they
do for CSV. Dates keep their own value, formulas give the result Excel saved, and
number formats are ignored: 0.5 shown as 50% is read as 0.5.

The mapping may name the sheet and the header row, as constants:

    {"sheet": {"constant": "Sales"}, "header_row": {"constant": 3}}

Without them the workbook must have one sheet with data, and the first row that
is not empty is the header. Errors name sheets, never cells.
"""

from __future__ import annotations

import io
import re
import warnings
import zipfile
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from ..contracts import DomainError

MAX_BYTES = 64 * 1024 * 1024
_MAX_EXPANDED_BYTES = 256 * 1024 * 1024
_MAX_COLUMNS = 500
_MAX_LISTED_SHEETS = 20
_MAX_LEADING_ROWS = 1000
# Parts of a number format that are text, not date or time codes.
_FORMAT_TEXT = re.compile(r'"[^"]*"|\\.|_.|\[(?!h+\]|m+\]|s+\])[^\]]*\]', re.I)
_OLD_OR_PROTECTED = bytes.fromhex("d0cf11e0a1b11ae1")


def load_excel_rows(
    path: Path, mapping: dict[str, Any], *, limit: int | None = None
) -> tuple[dict[str, str], ...]:
    """Read a bounded workbook from disk."""
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    except OSError:
        raise DomainError(
            "source_unavailable", {"reason": "excel_read_failed"}
        ) from None
    if len(data) > MAX_BYTES:
        raise DomainError("source_too_large", {})
    return parse_excel_rows(data, mapping, limit=limit)


def parse_excel_rows(
    data: bytes, mapping: dict[str, Any], *, limit: int | None = None
) -> tuple[dict[str, str], ...]:
    """Parse an immutable byte capture of one worksheet."""
    _check_container(data)
    try:
        with warnings.catch_warnings():
            # Styles and extensions openpyxl does not know never affect values.
            warnings.simplefilter("ignore")
            return _parse(data, mapping, limit)
    except DomainError:
        raise
    except Exception:
        # openpyxl raises many types on damaged XML, and their text may quote cells.
        raise DomainError(
            "source_unavailable", {"reason": "excel_read_failed"}
        ) from None


def _check_container(data: bytes) -> None:
    if data.startswith(_OLD_OR_PROTECTED):
        # The old .xls format and password-protected files share this container.
        raise DomainError(
            "source_unavailable", {"reason": "excel_old_format_or_password"}
        )
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            expanded = sum(item.file_size for item in archive.infolist())
    except (zipfile.BadZipFile, OSError, ValueError):
        raise DomainError(
            "source_unavailable", {"reason": "excel_read_failed"}
        ) from None
    if expanded > _MAX_EXPANDED_BYTES:
        raise DomainError("source_too_large", {})


def _parse(
    data: bytes, mapping: dict[str, Any], limit: int | None
) -> tuple[dict[str, str], ...]:
    header_row = _header_row(mapping)
    with _workbook(data, values=True) as book:
        name = _sheet_name(book, mapping)
        rows: list[dict[str, str]] = []
        numbers: list[int] = []
        header: dict[int, str] = {}
        header_number = 0
        saved: set[tuple[int, int]] = set()
        for number, cells in _cells(book[name], saved):
            if header_row is not None and number < header_row:
                continue
            if not header:
                if header_row is not None and number != header_row:
                    break
                header, header_number = _header(cells), number
                continue
            if limit is not None and len(rows) >= limit:
                break
            if any(index not in header for index in cells):
                raise DomainError("invalid_source_row", {"row": number})
            rows.append({key: cells.get(index, "") for index, key in header.items()})
            numbers.append(number)
    if not header:
        raise DomainError("invalid_source_data", {"reason": "invalid_excel_header"})
    _refuse_unsaved_formulas(data, name, header, header_number, rows, numbers, saved)
    return tuple(rows)


class _workbook:
    """Open a workbook for streaming and always close it."""

    def __init__(self, data: bytes, *, values: bool) -> None:
        from openpyxl import load_workbook

        self.book = load_workbook(
            io.BytesIO(data), read_only=True, data_only=values, keep_links=False
        )

    def __enter__(self) -> Any:
        return self.book

    def __exit__(self, *_error: object) -> None:
        self.book.close()


def _constant(mapping: dict[str, Any], key: str, kind: type) -> Any:
    if key not in mapping:
        return None
    value = mapping[key]
    if isinstance(value, dict) and set(value) == {"constant"}:
        constant = value["constant"]
        if type(constant) is kind and constant:
            return constant
    raise DomainError("invalid_source_mapping", {"reason": f"invalid_{key}"})


def _header_row(mapping: dict[str, Any]) -> int | None:
    row = _constant(mapping, "header_row", int)
    if row is not None and row < 1:
        raise DomainError("invalid_source_mapping", {"reason": "invalid_header_row"})
    return row


def _sheet_name(book: Any, mapping: dict[str, Any]) -> str:
    """The named sheet, or the only visible one that holds anything."""
    wanted = _constant(mapping, "sheet", str)
    visible = [s.title for s in book.worksheets if s.sheet_state == "visible"]
    if wanted is not None:
        if wanted in {sheet.title for sheet in book.worksheets}:
            return wanted
        raise DomainError("source_sheet_not_found", _listed(visible))
    filled = [n for n in visible if next(_cells(book[n]), None) is not None]
    if len(filled) == 1:
        return filled[0]
    if not filled:
        raise DomainError("invalid_source_data", {"reason": "invalid_excel_header"})
    raise DomainError("source_sheet_required", _listed(filled))


def _listed(names: list[str]) -> dict[str, object]:
    return {"sheets": names[:_MAX_LISTED_SHEETS]}


def _cells(
    sheet: Any, saved: set[tuple[int, int]] | None = None
) -> Iterator[tuple[int, dict[int, str]]]:
    """Row number and filled cells by column, for each row that is not empty.

    saved collects the cells whose formula really gave an empty text, as in
    =IF(A2="","",...). Excel marks their type; a result never saved has none.
    """
    sheet.reset_dimensions()  # Files can declare a size that is wrong.
    seen = False
    for number, row in enumerate(sheet.iter_rows(), start=1):
        if not seen and number > _MAX_LEADING_ROWS:
            return
        cells = {}
        for index, cell in enumerate(row):
            text = _text(cell)
            if text:
                cells[index] = text
            elif saved is not None and cell.data_type == "str":
                saved.add((number, index))
        if cells:
            seen = True
            if max(cells) >= _MAX_COLUMNS:
                raise DomainError("source_too_large", {"max_columns": _MAX_COLUMNS})
            yield number, cells


def _text(cell: Any) -> str:
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, str):
        return value if value.strip() else ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        # Excel has one date type. Only the cell's format says whether a midnight
        # is a day or a time of day.
        codes = _FORMAT_TEXT.sub("", cell.number_format).lower()
        whole_day = value.time() == time.min and "h" not in codes
        return value.date().isoformat() if whole_day else value.isoformat()
    if isinstance(value, timedelta):
        value = value / timedelta(days=1)  # The number Excel stores.
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer() and abs(value) < 2**53:
        return str(int(value))
    return str(value)


def _header(cells: dict[int, str]) -> dict[int, str]:
    names = {index: name.strip() for index, name in sorted(cells.items())}
    if len(set(names.values())) != len(names):
        raise DomainError("invalid_source_data", {"reason": "invalid_excel_header"})
    return names


def _refuse_unsaved_formulas(
    data: bytes,
    name: str,
    header: dict[int, str],
    header_number: int,
    rows: list[dict[str, str]],
    numbers: list[int],
    saved: set[tuple[int, int]],
) -> None:
    """Fail on a formula whose result was never saved: it would look empty.

    Excel saves results; files written by scripts often do not.
    """
    if not rows:
        return
    read = dict(zip(numbers, rows, strict=True))
    if all(all(row.values()) for row in rows) and len(read) == (
        numbers[-1] - header_number
    ):
        return
    with _workbook(data, values=False) as book:
        sheet = book[name]
        sheet.reset_dimensions()
        for number, cells in enumerate(sheet.iter_rows(max_row=numbers[-1]), start=1):
            if number <= header_number:
                continue
            row = read.get(number, {})
            for index, cell in enumerate(cells):
                if (
                    index in header
                    and cell.data_type == "f"
                    and not row.get(header[index])
                    and (number, index) not in saved
                ):
                    raise DomainError(
                        "invalid_source_row",
                        {"row": number, "reason": "formula_without_saved_result"},
                    )
