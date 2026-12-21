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


def _short_kinds(answer, tool_texts=()):
    keys = numbers.short_date_keys(answer, list(tool_texts))
    return [(m.text, m.kind) for m in numbers.scan(answer, keys)]


def test_a_short_iso_date_is_skipped_when_the_answer_has_a_full_iso_date():
    kinds = {
        kind for _, kind in _short_kinds("Updated 2026-12-20; the window is 12-22.")
    }
    assert kinds == {"date"}


def test_a_short_iso_date_is_skipped_when_a_tool_result_has_that_month_and_day():
    answer = "the window is 12-22"
    tool = '{"as_of": "2026-12-22T00:00:00+00:00", "median": 4}'
    keys = numbers.short_date_keys(answer, [tool])
    assert [m.kind for m in numbers.scan(answer, keys)] == ["date", "date"]


def test_a_short_range_with_no_dates_around_it_stays_two_checked_numbers():
    answer = "The band is 10-12 units."
    mentions = numbers.scan(answer, numbers.short_date_keys(answer, []))
    assert [m.value for m in mentions] == [Decimal(10), Decimal(12)]
    assert all(m.kind == "number" for m in mentions)


def test_a_short_range_stays_numbers_when_the_tool_only_has_other_days():
    answer = "The band is 10-12 units."
    tool = '{"as_of": "2026-03-01T00:00:00+00:00"}'
    mentions = numbers.scan(answer, numbers.short_date_keys(answer, [tool]))
    assert [m.kind for m in mentions] == ["number", "number"]


def test_a_short_range_becomes_a_date_when_the_answer_also_has_an_iso_date():
    # The stated rule: a full ISO date in the same answer makes short forms dates.
    answer = "Dated 2026-12-20, the band is 10-12."
    kinds = [m.kind for m in numbers.scan(answer, numbers.short_date_keys(answer, []))]
    assert "number" not in kinds


TOOL_WITH_UNIT = '{"unit": "downloads", "median": 4}'
PREFIX = "Dated 2026-12-22: "


def _mentions(answer, tool_texts=(TOOL_WITH_UNIT,)):
    short_keys = numbers.short_date_keys(answer, list(tool_texts))
    units = events.tool_units(list(tool_texts))
    return numbers.scan(answer, short_keys, units)


@pytest.mark.parametrize(
    "phrase",
    [
        "80-95 units",
        "45-60%",
        "13-40 units",
        "10-12%",
        "10-12 million",
        "10-12 downloads",
    ],
)
def test_a_short_range_followed_by_a_unit_or_scale_is_checked_as_numbers(phrase):
    mentions = _mentions(PREFIX + phrase + ".")
    after_date = [m for m in mentions if m.start >= len(PREFIX)]
    assert [m.kind for m in after_date] == ["number", "number"]


@pytest.mark.parametrize("phrase", ["on 12-22", "12-20 (30,123,818)"])
def test_a_short_form_with_no_unit_after_it_is_a_date(phrase):
    prefix = "Dated 2026-12-22, "
    mentions = _mentions(prefix + phrase + ".")
    short = [m for m in mentions if m.start >= len(prefix)][:2]
    assert [m.kind for m in short] == ["date", "date"]


def test_an_impossible_day_is_not_a_date_even_with_an_iso_date_in_the_answer():
    prefix = "Dated 2026-12-22, the band is "
    mentions = _mentions(prefix + "02-30 items.")
    short = [m for m in mentions if m.start >= len(prefix)][:2]
    assert [m.kind for m in short] == ["number", "number"]
