#!/usr/bin/env python3
"""Label the numbers in an assistant's final answer by where they came from.

Each number in the final answer is compared with the numbers in the tool results
of the same conversation and with the numbers the user wrote. It is labelled:

  from_tool        it matches a Forecast Anything tool result, at the precision
                   it is written with
  from_user        it matches a number the user wrote
  from_other_tool  it matches only another tool's result (Bash, Read, ...)
  unexplained      it matches nothing: the assistant may have computed it

Dates, date ranges, list numbering and identifiers (v2, H2, run-7, 20th) are
reported as skipped, and identifiers are listed by name. The final answer is the
assistant text after the last user prompt or tool result.

Input is a Claude Code transcript (.jsonl, as stored under
~/.claude/projects/<project>/<session>.jsonl) or a JSON list of events:

    [{"role": "user", "text": "..."},
     {"role": "tool", "name": "get_forecast_presentation", "output": "..."},
     {"role": "assistant", "text": "..."}]

The modules next to this file hold the rules: provenance_numbers.py finds and
matches numbers, provenance_events.py reads conversations and tool results.

Limit: this finds leaks; it does not prove there are none. A wrong number that
happens to equal a number in a tool result is labelled from_tool.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from provenance_events import (
    Event,
    bare_tool_name,
    final_answer,
    forecast_tool_names,
    load_events,
    tool_units,
    tool_values,
)
from provenance_numbers import (
    Mention,
    mask_spans,
    matches,
    scan,
    short_date_keys,
    word_around,
)

LABELS = ("from_tool", "from_user", "from_other_tool", "unexplained")


@dataclass(frozen=True)
class Finding:
    text: str
    value: str
    label: str
    source: str
    context: str


@dataclass(frozen=True)
class Report:
    final_answer_chars: int
    findings: tuple[Finding, ...]
    skipped: dict[str, int]
    identifiers: tuple[str, ...]

    @property
    def counts(self) -> Counter[str]:
        return Counter(finding.label for finding in self.findings)


Pool = list[tuple[str, Decimal]]


def _window(text: str, start: int, end: int, margin: int = 60) -> str:
    """The text around a span, cut at word boundaries."""
    low = text.rfind(" ", 0, max(start - margin, 0)) + 1
    high = text.find(" ", min(end + margin, len(text)))
    high = len(text) if high == -1 else high
    return " ".join(text[low:high].split())


def _label(
    mention: Mention, forecast: Pool, user: Pool, other: Pool
) -> tuple[str, str]:
    # Order matters: a number the forecast tools produced wins over the rest.
    for pool, label in ((forecast, "from_tool"), (user, "from_user")):
        for source, value in pool:
            if matches(mention, value):
                return label, source
    for source, value in other:
        if matches(mention, value):
            return "from_other_tool", source
    return "unexplained", ""


def _pools(events: list[Event]) -> tuple[Pool, Pool, Pool]:
    forecast_tools = forecast_tool_names()
    forecast: Pool = []
    other: Pool = []
    user: Pool = []
    for event in events:
        if event.role == "tool":
            source = bare_tool_name(event.name)
            pool = forecast if source in forecast_tools else other
            pool.extend((source, value) for value in tool_values(event.text))
        elif event.role == "user":
            user.extend(
                ("user", m.signed_value) for m in scan(event.text) if m.kind == "number"
            )
    return forecast, user, other


def check(events) -> Report:
    answer = final_answer(events)
    forecast, user, other = _pools(events)
    tool_texts = [event.text for event in events if event.role == "tool"]
    short_keys = short_date_keys(answer, tool_texts)
    units = tool_units(tool_texts)
    spans = mask_spans(answer, short_keys, units)
    skipped: Counter[str] = Counter(
        kind for _, _, kind in spans if kind != "identifier"
    )
    identified: list[tuple[int, str]] = [
        (start, answer[start:end]) for start, end, kind in spans if kind == "identifier"
    ]
    findings: list[Finding] = []
    for mention in scan(answer, short_keys, units):
        inside = any(s <= mention.start < e for s, e, _ in spans)
        if mention.kind == "identifier" and not inside:
            word = word_around(answer, mention.start, mention.start + len(mention.text))
            identified.append((mention.start, word))
        if mention.kind != "number":
            continue
        label, source = _label(mention, forecast, user, other)
        context = ""
        if label in ("unexplained", "from_other_tool"):
            context = _window(answer, mention.start, mention.start + len(mention.text))
        findings.append(
            Finding(
                text=mention.text,
                value=format(mention.value.normalize(), "f"),
                label=label,
                source=source,
                context=context,
            )
        )
    identifiers = tuple(word for _, word in sorted(identified))
    skipped["identifier"] = len(identifiers)
    skipped = Counter({k: v for k, v in skipped.items() if v})
    return Report(
        final_answer_chars=len(answer),
        findings=tuple(findings),
        skipped=dict(skipped),
        identifiers=identifiers,
    )


def report_dict(report: Report) -> dict[str, object]:
    counts = report.counts
    return {
        "final_answer_chars": report.final_answer_chars,
        "counts": {
            **{label: counts[label] for label in LABELS},
            "skipped": report.skipped,
        },
        "skipped_identifiers": list(report.identifiers),
        "numbers": [
            {
                "text": finding.text,
                "value": finding.value,
                "label": finding.label,
                "source": finding.source,
                **({"context": finding.context} if finding.context else {}),
            }
            for finding in report.findings
        ],
    }


def render_text(report: Report) -> str:
    counts = report.counts
    summary = "  ".join(f"{label} {counts[label]}" for label in LABELS)
    lines = [f"{summary}  skipped {sum(report.skipped.values())}"]
    for finding in report.findings:
        source = finding.source or "-"
        lines.append(f"{finding.label:<16} {finding.text:<14} {source}")
        if finding.context:
            lines.append(f"    …{finding.context}…")
    identifiers = ", ".join(report.identifiers) or "none"
    lines.append(f"skipped identifiers: {identifiers}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Label the numbers in a conversation's final answer."
    )
    parser.add_argument("transcript", type=Path)
    parser.add_argument(
        "--format", choices=("auto", "claude-code", "json"), default="auto"
    )
    parser.add_argument("--text", action="store_true", help="print a table")
    parser.add_argument(
        "--fail-on-unexplained",
        action="store_true",
        help="exit 1 when any number is unexplained or from another tool",
    )
    args = parser.parse_args(argv)
    try:
        report = check(load_events(args.transcript, args.format))
    except (OSError, ValueError) as error:
        print(f"check_number_provenance: {error}", file=sys.stderr)
        return 2
    if args.text:
        print(render_text(report))
    else:
        print(json.dumps(report_dict(report), indent=2, ensure_ascii=False))
    counts = report.counts
    leaks = counts["unexplained"] + counts["from_other_tool"]
    return 1 if args.fail_on_unexplained and leaks else 0


if __name__ == "__main__":
    sys.exit(main())
