"""Find the numbers in a text and decide whether a written number matches a value.

Written forms: English and Italian notation (1,432,719 and 1.432.719,5), scale
letters attached or spaced (37k, 30.3M, 37 M), scale words (30.3 million, 30,3
milioni, 30 mila), attached units (1.4x, 3.7pp, 30d) and a percent sign.

Dates, date ranges, list numbers and identifiers (v2, H2, run-7, 20th) are spans
that are reported, not checked. A plain range such as 100-120 is two numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, Overflow, localcontext

MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|"
    "november|december|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|"
    "agosto|settembre|ottobre|novembre|dicembre|jan|feb|mar|apr|jun|jul|aug|"
    "sep|sept|oct|nov|dec|gen|giu|lug|ott|dic"
)
# A day or a day range: "21", "21-28", "21\u201328", optionally with an ordinal.
RANGE_TAIL = r"[ \t]*[-\u2013][ \t]*\d{1,2}(?:st|nd|rd|th)?"
# Spans checked before any number. The group that matched decides the kind.
MASK = re.compile(
    r"(?P<iso>\d{4}-\d{2}-\d{2})"
    r"|(?P<day>\d{1,2}[./]\d{1,2}[./]\d{2,4})"
    r"|(?P<time>\d{1,2}:\d{2}(?::\d{2})?)"
    r"|(?P<version>\d+\.\d{1,2}\.\d{1,2})"
    r"|(?P<list>(?m:^[ \t]*(?:[-*][ \t]+)?\d+[.)])(?=[ \t]))"
    rf"|(?P<month>\b(?:{MONTHS})[ \t]+\d{{1,2}}(?:st|nd|rd|th)?(?:{RANGE_TAIL})?"
    rf"(?:,?[ \t]+\d{{4}})?\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?(?:{RANGE_TAIL})?[ \t]+(?:{MONTHS})\b"
    rf"(?:[ \t]+\d{{4}})?"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?[ \t]+(?:to|and|al|a|e)[ \t]+"
    rf"\d{{1,2}}(?:st|nd|rd|th)?[ \t]+(?:{MONTHS})\b)",
    re.IGNORECASE,
)
MASK_KIND = {
    "iso": "date",
    "day": "date",
    "time": "date",
    "month": "date",
    "list": "list",
    "version": "identifier",
}
# Thousands separators are read by shape: "1,432,719" and "1.432.719" are
# grouped; "1.234" and "12,5" are decimals.
NUMBER = re.compile(
    r"(?P<sign>[-\u2212+])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:\.\d{3})+,\d+"
    r"|\d{1,3}(?:\.\d{3}){2,}|\d+(?:[.,]\d+)?)"
    r"(?P<exp>[eE][-+]?\d+)?"
)
# What may follow a number and changes its value or its unit.
AFTER = re.compile(
    r"(?P<pct>%)"
    r"|(?P<letter>[kKmMbB])(?!\w)"
    r"|(?P<unit>pp|x|d|h)(?!\w)"
    r"|[ \u00a0]*(?i:(?P<word>thousand|million|billion|mila|milioni|milione"
    r"|miliardi|miliardo|mln|mld))(?![A-Za-z])"
    r"|[ \u00a0](?P<spaced>[KMB])(?!\w)"
)
LETTER_SCALE = {
    "k": Decimal(10) ** 3,
    "K": Decimal(10) ** 3,
    "m": Decimal(10) ** 6,
    "M": Decimal(10) ** 6,
    "b": Decimal(10) ** 9,
    "B": Decimal(10) ** 9,
}
WORD_SCALE = {
    "thousand": Decimal(10) ** 3,
    "mila": Decimal(10) ** 3,
    "million": Decimal(10) ** 6,
    "milioni": Decimal(10) ** 6,
    "milione": Decimal(10) ** 6,
    "mln": Decimal(10) ** 6,
    "billion": Decimal(10) ** 9,
    "miliardi": Decimal(10) ** 9,
    "miliardo": Decimal(10) ** 9,
    "mld": Decimal(10) ** 9,
}
MAX_EXPONENT = 30  # larger exponents are hashes or ids, not figures
# Full ISO dates, and short month-day forms such as "12-22" that only count as
# dates when the same answer or a tool result shows that month and day.
ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
SHORT_ISO = re.compile(r"\b(\d{2})-(\d{2})\b")
DAYS_IN_MONTH = {
    1: 31,
    2: 29,
    3: 31,
    4: 30,
    5: 31,
    6: 30,
    7: 31,
    8: 31,
    9: 30,
    10: 31,
    11: 30,
    12: 31,
}
# A unit or scale after a short form makes it a range, never a date.
UNIT_OR_SCALE_AFTER = re.compile(
    r"[ \u00a0]*(?:%|pp\b|x\b|[kKmMbB]\b"
    r"|(?i:thousand|million|billion|mila|milioni|milione|miliardi|miliardo|mln|mld)\b)"
)
NEXT_WORD = re.compile(r"[ \u00a0]*([A-Za-z]+)")


@dataclass(frozen=True)
class Mention:
    text: str
    start: int
    kind: str  # number, date, list or identifier
    magnitude: Decimal  # as written, in its own unit: 30.3 for 30.3M
    decimals: int  # digits written after the decimal point
    scale: Decimal  # what one written unit is worth: 10**6 for M
    signed: bool
    negative: bool
    percent: bool

    @property
    def value(self) -> Decimal:
        return self.magnitude * self.scale

    @property
    def signed_value(self) -> Decimal:
        return -self.value if self.negative else self.value


def _wordy(char: str) -> bool:
    return char.isalnum() or char == "_"


def _parse_number(num: str) -> tuple[Decimal, int]:
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", num):
        clean = num.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}", num):
        clean = num.replace(".", "").replace(",", ".")
    else:
        clean = num.replace(",", ".")
    decimals = len(clean.split(".")[1]) if "." in clean else 0
    return Decimal(clean), decimals


def word_around(text: str, start: int, end: int) -> str:
    """The identifier-like word that contains a span, such as run-7 or v2."""
    low, high = start, end
    while low > 0 and (_wordy(text[low - 1]) or text[low - 1] == "-"):
        low -= 1
    while high < len(text) and (_wordy(text[high]) or text[high] == "-"):
        high += 1
    return text[low:high]


def short_date_keys(answer: str, tool_texts: list[str]) -> frozenset[str]:
    """The "MM-DD" forms that count as dates in this answer.

    A short form is a date when the answer contains a full ISO date, or when a tool
    result has a full ISO date with that month and day. Otherwise "10-12" is a range.
    """
    keys = {
        f"{month}-{day}"
        for text in tool_texts
        for _, month, day in ISO_DATE.findall(text)
    }
    if ISO_DATE.search(answer):
        keys |= {f"{m}-{d}" for m, d in SHORT_ISO.findall(answer)}
    return frozenset(keys)


def _possible_date(month: int, day: int) -> bool:
    return 1 <= month <= 12 and 1 <= day <= DAYS_IN_MONTH[month]


def _unit_follows(text: str, end: int, units: frozenset[str]) -> bool:
    if UNIT_OR_SCALE_AFTER.match(text, end):
        return True
    word = NEXT_WORD.match(text, end)
    return word is not None and word.group(1).lower() in units


def mask_spans(
    text: str,
    short_keys: frozenset[str] = frozenset(),
    units: frozenset[str] = frozenset({"units"}),
) -> list[tuple[int, int, str]]:
    """The spans that are not numbers: dates, list numbers, versions, identifiers."""
    spans = [
        (match.start(), match.end(), MASK_KIND[match.lastgroup or "iso"])
        for match in MASK.finditer(text)
    ]
    # A short form inside a full date or another span is already covered.
    spans.extend(
        (match.start(), match.end(), "date")
        for match in SHORT_ISO.finditer(text)
        if f"{match.group(1)}-{match.group(2)}" in short_keys
        and _possible_date(int(match.group(1)), int(match.group(2)))
        and not _unit_follows(text, match.end(), units)
        and not any(s <= match.start() < e for s, e, _ in spans)
    )
    return spans


def scan(
    text: str,
    short_keys: frozenset[str] = frozenset(),
    units: frozenset[str] = frozenset({"units"}),
) -> list[Mention]:
    """Every number in the text, with the kind of span it sits in."""
    masks = mask_spans(text, short_keys, units)
    found = []
    for match in NUMBER.finditer(text):
        start, end = match.start(), match.end()
        sign = match.group("sign")
        if sign and start and text[start - 1].isdigit():
            # A hyphen after a digit is a range, so the second number is positive.
            sign, start = None, match.start("num")
        kind = next((k for s, e, k in masks if s <= start < e), "number")
        before = text[start - 1] if start else ""
        scale = Decimal(1)
        percent = False
        after = AFTER.match(text, end)
        if after:
            end = after.end()
            if after.group("pct"):
                percent = True
            elif after.group("letter"):
                scale = LETTER_SCALE[after.group("letter")]
            elif after.group("word"):
                scale = WORD_SCALE[after.group("word").lower()]
            elif after.group("spaced"):
                scale = LETTER_SCALE[after.group("spaced")]
        after_char = text[end] if end < len(text) else ""
        if kind == "number" and (_wordy(before) or _wordy(after_char)):
            kind = "identifier"
        try:
            magnitude, decimals = _parse_number(match.group("num"))
        except InvalidOperation:
            magnitude, decimals, kind = Decimal(0), 0, "identifier"
        exponent = int(match.group("exp")[1:]) if match.group("exp") else 0
        if abs(exponent) > MAX_EXPONENT:
            kind, exponent = "identifier", 0
        found.append(
            Mention(
                text=text[start:end],
                start=start,
                kind=kind,
                magnitude=magnitude,
                decimals=decimals,
                scale=scale * Decimal(10) ** exponent,
                signed=sign is not None,
                negative=sign in ("-", "\u2212"),
                percent=percent,
            )
        )
    return found


def matches(mention: Mention, value: Decimal) -> bool:
    """True when the written number is the value rounded to the written precision."""
    if mention.signed and (value < 0) != mention.negative:
        return False
    absolute = abs(value)
    candidates = (absolute * 100, absolute) if mention.percent else (absolute,)
    unit = Decimal(1).scaleb(-mention.decimals)
    with localcontext() as context:
        context.prec = 100
        try:
            return any(
                (candidate / mention.scale).quantize(unit, rounding=ROUND_HALF_UP)
                == mention.magnitude
                for candidate in candidates
            )
        except (InvalidOperation, Overflow):
            return False
