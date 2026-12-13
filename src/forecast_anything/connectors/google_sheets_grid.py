"""Read the independently requested Sheets v4 grid without losing cell positions."""

from __future__ import annotations

from itertools import chain
from math import isfinite
from typing import Any

from ..contracts import DomainError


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


def _cell_text(cell: Any) -> str:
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
        if bool(display) != bool(value):
            raise _invalid_grid()
        return display
    is_number = type(value) is int or (type(value) is float and isfinite(value))
    if display and (
        (kind == "numberValue" and is_number)
        or (kind == "boolValue" and type(value) is bool)
    ):
        return display
    raise _invalid_grid()


def _row_text(row: Any, width: int) -> tuple[str, ...]:
    if not isinstance(row, dict):
        raise _invalid_grid()
    values = row.get("values", [])
    if not isinstance(values, list) or len(values) > width:
        raise _invalid_grid()
    return (
        *(_cell_text(cell) for cell in values),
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
    expected = chain((headers,), (tuple(row.values()) for row in csv_rows))
    if len(rows) != len(csv_rows) + 1 or any(
        _row_text(raw, len(headers)) != csv_row
        for raw, csv_row in zip(rows, expected, strict=True)
    ):
        raise DomainError("invalid_source_data", {"reason": "sheets_csv_grid_mismatch"})
