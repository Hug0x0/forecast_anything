"""Load a saved conversation and read the numbers each tool result holds.

Claude Code transcripts (.jsonl) and JSON event lists (.json) become one list of
Event values. A tool result that is JSON contributes the numbers in its values,
including numbers inside string values, but not its keys. Any other result is
read as text.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from provenance_numbers import scan

from forecast_anything.mcp_adapter.catalog import PROFILES

# Harness-inserted blocks are neither the user's words nor a tool's numbers.
HARNESS_BLOCK = re.compile(r"<(system-reminder|local-command-caveat)>.*?</\1>", re.S)
QUANTILE_LEVEL = re.compile(r"[-+]?\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Event:
    role: str  # user, assistant or tool
    text: str
    name: str = ""


def _clean(text: str) -> str:
    return HARNESS_BLOCK.sub("", text)


def _result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        block.get("text", "")
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )


def events_from_list(data: object) -> list[Event]:
    if not isinstance(data, list):
        raise ValueError("expected a JSON list of events")
    events = []
    for index, item in enumerate(data, 1):
        role = item.get("role") if isinstance(item, dict) else None
        if role == "tool":
            output = str(item.get("output", ""))
            events.append(Event("tool", _clean(output), str(item.get("name", "tool"))))
        elif role in ("user", "assistant"):
            events.append(Event(role, _clean(str(item.get("text", "")))))
        else:
            raise ValueError(f"event {index}: unknown role {role!r}")
    return events


def events_from_transcript(lines: list[str]) -> list[Event]:
    names: dict[str, str] = {}
    events: list[Event] = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"line {number}: not JSON") from error
        kind = record.get("type")
        if kind not in ("user", "assistant"):
            continue
        if record.get("isSidechain") or record.get("isMeta"):
            continue
        content = (record.get("message") or {}).get("content")
        if isinstance(content, str):
            events.append(Event(kind, _clean(content)))
            continue
        for block in content or []:
            block_type = block.get("type")
            if block_type == "text":
                events.append(Event(kind, _clean(block.get("text", ""))))
            elif block_type == "tool_use":
                names[block.get("id", "")] = block.get("name", "tool")
            elif block_type == "tool_result":
                name = names.get(block.get("tool_use_id", ""), "tool")
                text = _clean(_result_text(block.get("content")))
                events.append(Event("tool", text, name))
    return events


def load_events(path: Path, fmt: str = "auto") -> list[Event]:
    if fmt == "auto":
        fmt = "claude-code" if path.suffix == ".jsonl" else "json"
    text = path.read_text(encoding="utf-8")
    if fmt == "claude-code":
        return events_from_transcript(text.splitlines())
    return events_from_list(json.loads(text))


def final_answer(events: list[Event]) -> str:
    """The assistant text after the last user prompt or tool result."""
    last = max(
        (index for index, event in enumerate(events) if event.role != "assistant"),
        default=-1,
    )
    parts = [e.text for e in events[last + 1 :] if e.role == "assistant"]
    answer = "\n\n".join(part for part in parts if part.strip())
    if not answer:
        raise ValueError("no assistant answer after the last prompt or tool result")
    return answer


def bare_tool_name(name: str) -> str:
    """mcp__Forecast_Anything__get_forecast_presentation -> get_forecast_presentation."""
    return re.sub(r"^mcp__.+?__", "", name)


def forecast_tool_names() -> frozenset[str]:
    """Every tool of the full Forecast Anything profile."""
    return frozenset(tool.name for tool in PROFILES["full"])


def _json_values(data: object) -> list[Decimal]:
    if isinstance(data, bool) or data is None:
        return []
    if isinstance(data, (int, float)):
        return (
            []
            if isinstance(data, float) and not math.isfinite(data)
            else [Decimal(repr(data))]
        )
    if isinstance(data, str):
        return [m.signed_value for m in scan(data) if m.kind == "number"]
    if isinstance(data, dict):
        values: list[Decimal] = []
        for key, item in data.items():
            if key == "quantiles" and isinstance(item, dict):
                # Quantile levels are data: "0.1" and "0.9" are the 10% and 90% points.
                values.extend(Decimal(k) for k in item if QUANTILE_LEVEL.fullmatch(k))
            values.extend(_json_values(item))
        return values
    if isinstance(data, list):
        return [value for item in data for value in _json_values(item)]
    return []


def _collect_units(data: object, units: set[str]) -> None:
    if isinstance(data, dict):
        for key, item in data.items():
            if key == "unit" and isinstance(item, str) and item.strip():
                units.add(item.strip().lower())
            _collect_units(item, units)
    elif isinstance(data, list):
        for item in data:
            _collect_units(item, units)


def tool_units(texts: list[str]) -> frozenset[str]:
    """The unit names tool results declare, plus "units": words that make a short form a range."""
    units = {"units"}
    for text in texts:
        try:
            _collect_units(json.loads(text), units)
        except json.JSONDecodeError:
            continue
    return frozenset(units)


def tool_values(text: str) -> list[Decimal]:
    """The signed numbers a tool result holds: JSON values, or text otherwise."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [m.signed_value for m in scan(text) if m.kind == "number"]
    return _json_values(data)
