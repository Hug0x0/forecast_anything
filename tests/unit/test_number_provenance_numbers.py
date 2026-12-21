"""Numbers: how each written number is read and when it matches a value."""

import importlib
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "number_provenance"
SCRIPTS = str(ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

numbers = importlib.import_module("provenance_numbers")
events = importlib.import_module("provenance_events")
checker = importlib.import_module("check_number_provenance")


def _labels(rows):
    report = checker.check(events.events_from_list(rows))
    return {
        finding.text: (finding.label, finding.source) for finding in report.findings
    }


def _kinds(text):
    return {mention.kind for mention in numbers.scan(text)}


@pytest.mark.parametrize(
    ("text", "magnitude", "decimals", "scale"),
    [
        ("1,432,719", "1432719", 0, "1"),
        ("1.432.719", "1432719", 0, "1"),
        ("1.432.719,5", "1432719.5", 1, "1"),
        ("12,5", "12.5", 1, "1"),
        ("1.234", "1.234", 3, "1"),
        ("3,5%", "3.5", 1, "1"),
        ("30.3M", "30.3", 1, "1000000"),
        ("2.5B", "2.5", 1, "1000000000"),
        ("1e3", "1", 0, "1000"),
    ],
)
def test_numbers_are_read_in_english_and_italian_notation(
    text, magnitude, decimals, scale
):
    (mention,) = numbers.scan(text)
    assert mention.kind == "number"
    assert mention.magnitude == Decimal(magnitude)
    assert mention.decimals == decimals
    assert mention.scale == Decimal(scale)


@pytest.mark.parametrize(
    ("written", "value", "expected"),
    [
        ("30.3M", 30_340_000, True),
        ("30.3M", 30_360_000, False),
        ("30M", 29_500_000, True),
        ("30M", 30_600_000, False),
        ("1.43M", 1_432_718.66, True),
        ("1.43M", 1_436_000, False),
        ("2.5", 2.54, True),
        ("2.5", 2.56, False),
        ("1,432,719", 1_432_719.4, True),
        ("1,432,719", 1_432_718.4, False),
    ],
)
def test_a_rounded_number_matches_only_at_the_precision_it_is_written_with(
    written, value, expected
):
    (mention,) = numbers.scan(written)
    assert numbers.matches(mention, Decimal(str(value))) is expected


def test_a_written_sign_must_match_and_an_unsigned_number_matches_either_sign():
    assert numbers.matches(numbers.scan("-3.2")[0], Decimal("-3.2"))
    assert not numbers.matches(numbers.scan("-3.2")[0], Decimal("3.2"))
    assert numbers.matches(numbers.scan("3.2")[0], Decimal("-3.2"))


def test_percentages_match_a_ratio_or_a_percentage_value():
    mention = numbers.scan("12.5%")[0]
    assert numbers.matches(mention, Decimal("0.125"))
    assert numbers.matches(mention, Decimal("12.5"))
    assert not numbers.matches(numbers.scan("12%")[0], Decimal("0.5"))


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("37k", 37_000),
        ("37K", 37_000),
        ("37m", 37_000_000),
        ("1.4x", Decimal("1.4")),
        ("3.7pp", Decimal("3.7")),
        ("30d", 30),
    ],
)
def test_attached_scales_and_units_are_checked(text, value):
    (mention,) = numbers.scan(text)
    assert mention.kind == "number"
    assert numbers.matches(mention, Decimal(str(value)))
    assert not numbers.matches(mention, Decimal(str(value)) * 2)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("30.3 million", 30_300_000),
        ("30.3 M", 30_300_000),
        ("2 billion", 2_000_000_000),
        ("30 thousand", 30_000),
        ("30,3 milioni", 30_300_000),
        ("2 miliardi", 2_000_000_000),
        ("30 mila", 30_000),
    ],
)
def test_scale_words_are_read_in_english_and_italian(text, value):
    (mention,) = numbers.scan(text)
    assert mention.kind == "number"
    assert numbers.matches(mention, Decimal(value))
    assert not numbers.matches(mention, Decimal(value) * 2)


@pytest.mark.parametrize("text", ["v2", "H2", "run-7", "20th"])
def test_identifiers_are_kept_out_of_the_check(text):
    assert "number" not in _kinds(text)


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-20",
        "20 dicembre",
        "Dec 20",
        "December 20, 2026",
        "20 December 2026",
        "Dec 21-28",
        "Dec 21\u201328",
        "21-28 December",
        "from 21 to 28 December",
        "1. first item",
        "1.0.0",
        "10:30",
    ],
)
def test_dates_date_ranges_and_list_numbers_are_not_numbers(text):
    assert "number" not in _kinds(text)


def test_a_plain_numeric_range_is_two_numbers():
    values = [mention.value for mention in numbers.scan("100-120")]
    assert values == [Decimal(100), Decimal(120)]
    assert all(mention.kind == "number" for mention in numbers.scan("100-120"))


def test_a_json_tool_result_contributes_its_values_not_its_text():
    assert events.tool_values("[100,120,130]") == [
        Decimal(100),
        Decimal(120),
        Decimal(130),
    ]
    values = events.tool_values(
        '{"median": 1.5, "note": "37 downloads", "day_7": "ok"}'
    )
    assert Decimal("1.5") in values
    assert Decimal(37) in values
    assert Decimal(7) not in values  # the 7 is in a key, not a value
    assert events.tool_values('{"ok": true, "n": null, "x": 3}') == [Decimal(3)]


def test_a_plain_text_tool_result_is_read_as_text():
    assert events.tool_values("median 48.7") == [Decimal("48.7")]


def test_numbers_in_a_json_list_are_each_a_value_and_a_wrong_one_is_unexplained():
    labels = _labels(
        [
            {"role": "user", "text": "Values?"},
            {
                "role": "tool",
                "name": "get_forecast_presentation",
                "output": "[100,120,130]",
            },
            {"role": "assistant", "text": "Values 100 and 130, not 110."},
        ]
    )
    assert labels["100"] == ("from_tool", "get_forecast_presentation")
    assert labels["130"] == ("from_tool", "get_forecast_presentation")
    assert labels["110"] == ("unexplained", "")
