"""Read the independently requested Sheets v4 grid without losing cell positions."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from ..contracts import DomainError

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PLAIN_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
_SHEETS_EPOCH = date(1899, 12, 30)


def _invalid_grid() -> DomainError:
    return DomainError("invalid_source_data", {"reason": "invalid_sheets_grid"})


def _sheets(payload: Any, spreadsheet_id: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise _invalid_grid()
    if payload.get("spreadsheetId") != spreadsheet_id:
        raise DomainError("source_unavailable", {"reason": "sheets_identity_mismatch"})
    sheets = payload.get("sheets")
    if not isinstance(sheets, list) or any(
        not isinstance(sheet, dict) for sheet in sheets
    ):
        raise _invalid_grid()
    return sheets


def _properties(sheet: dict[str, Any]) -> dict[str, Any]:
    prop = sheet.get("properties")
    if (
        not isinstance(prop, dict)
        or type(prop.get("sheetId")) is not int
        or prop["sheetId"] < 0
        or not isinstance(prop.get("title"), str)
        or not prop["title"]
        or type(prop.get("hidden", False)) is not bool
    ):
        raise _invalid_grid()
    return prop


def tab_title(payload: Any, spreadsheet_id: str, gid: int) -> str:
    properties = [_properties(sheet) for sheet in _sheets(payload, spreadsheet_id)]
    matches = [prop for prop in properties if prop["sheetId"] == gid]
    if not matches:
        raise DomainError("source_unavailable", {"reason": "sheets_tab_missing"})
    match = matches[0]
    title = match["title"]
    if len(matches) != 1 or sum(prop["title"] == title for prop in properties) != 1:
        raise DomainError("source_unavailable", {"reason": "sheets_tab_ambiguous"})
    if match.get("hidden", False) or match.get("sheetType") != "GRID":
        raise DomainError(
            "source_unavailable", {"reason": "sheets_tab_not_visible_grid"}
        )
    return title


def _number_matches(
    display: str, value: int | Decimal, *, clock: bool, quantity: bool
) -> bool:
    if not quantity and _ISO_DATE.fullmatch(display):
        try:
            return value == (date.fromisoformat(display) - _SHEETS_EPOCH).days
        except ValueError:
            return False
    if clock or not _PLAIN_NUMBER.fullmatch(display):
        return False
    return Decimal(display) == value


def _cell_text(cell: Any, *, clock: bool, quantity: bool) -> str:
    if not isinstance(cell, dict):
        raise _invalid_grid()
    display = cell.get("formattedValue", "")
    effective = cell.get("effectiveValue", {})
    if not isinstance(display, str) or not isinstance(effective, dict):
        raise _invalid_grid()
    if not effective:
        if display:
            raise _invalid_grid()
        return ""
    if len(effective) != 1:
        raise _invalid_grid()
    kind, value = next(iter(effective.items()))
    if kind == "stringValue" and isinstance(value, str):
        matches = display == value
    elif kind == "boolValue" and type(value) is bool and display:
        matches = display == ("TRUE" if value else "FALSE")
    elif (
        kind == "numberValue"
        and display
        and (type(value) is int or (isinstance(value, Decimal) and value.is_finite()))
    ):
        matches = _number_matches(display, value, clock=clock, quantity=quantity)
    else:
        raise _invalid_grid()
    if not matches:
        raise DomainError("invalid_source_data", {"reason": "sheets_lossy_cell"})
    return display


def _row_text(
    row: Any,
    width: int,
    *,
    clocks: frozenset[int] = frozenset(),
    quantity: int | None = None,
) -> tuple[str, ...]:
    if not isinstance(row, dict):
        raise _invalid_grid()
    values = row.get("values", [])
    if not isinstance(values, list) or len(values) > width:
        raise _invalid_grid()
    return (
        *(
            _cell_text(cell, clock=index in clocks, quantity=index == quantity)
            for index, cell in enumerate(values)
        ),
        *("" for _ in range(width - len(values))),
    )


def _verified_sheet(
    payload: Any, spreadsheet_id: str, gid: int, title: str
) -> dict[str, Any]:
    sheets = _sheets(payload, spreadsheet_id)
    if len(sheets) == 1:
        prop = _properties(sheets[0])
        if (
            prop["sheetId"] == gid
            and prop["title"] == title
            and not prop.get("hidden", False)
            and prop.get("sheetType") == "GRID"
        ):
            return sheets[0]
    raise DomainError("source_unavailable", {"reason": "sheets_identity_mismatch"})


def verify_grid(
    payload: Any,
    spreadsheet_id: str,
    gid: int,
    title: str,
    headers: tuple[str, ...],
    csv_rows: tuple[dict[str, str], ...],
    *,
    mapping: Mapping[str, Any],
) -> None:
    sheet = _verified_sheet(payload, spreadsheet_id, gid, title)
    grids = sheet.get("data")
    if not isinstance(grids, list) or len(grids) != 1 or not isinstance(grids[0], dict):
        raise _invalid_grid()
    grid = grids[0]
    for field in ("startRow", "startColumn"):
        offset = grid.get(field, 0)
        if type(offset) is not int or offset != 0:
            raise _invalid_grid()
    rows = grid.get("rowData")
    if not isinstance(rows, list) or not rows:
        raise _invalid_grid()
    availability = mapping.get("available_at")
    if isinstance(availability, dict):
        availability = availability.get("column")
    clocks = frozenset(
        index
        for index, column in enumerate(headers)
        if column in (mapping.get("event_time"), availability)
    )
    quantity = next(
        (
            index
            for index, column in enumerate(headers)
            if column == mapping.get("value")
        ),
        None,
    )
    width = len(headers)
    if (
        len(rows) != len(csv_rows) + 1
        or _row_text(rows[0], width) != headers
        or any(
            _row_text(raw, width, clocks=clocks, quantity=quantity)
            != tuple(csv_row.values())
            for raw, csv_row in zip(rows[1:], csv_rows, strict=True)
        )
    ):
        raise DomainError("invalid_source_data", {"reason": "sheets_csv_grid_mismatch"})
