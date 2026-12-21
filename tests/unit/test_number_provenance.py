"""Conversations: labels, tool sources, the final answer and the command line."""

import importlib
import json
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


def _fixture(name):
    return events.load_events(FIXTURES / name)


def test_identifiers_are_listed_by_name_in_the_report_and_the_text_output():
    report = checker.check(
        events.events_from_list(
            [
                {"role": "user", "text": "Ids?"},
                {"role": "tool", "name": "get_forecast_presentation", "output": "[1]"},
                {"role": "assistant", "text": "Runs v2, H2, run-7 and the 20th."},
            ]
        )
    )
    assert report.identifiers == ("v2", "H2", "run-7", "20th")
    assert "skipped identifiers: v2, H2, run-7, 20th" in checker.render_text(report)


def test_a_date_range_is_one_skipped_span():
    report = checker.check(
        events.events_from_list(
            [
                {"role": "user", "text": "Range?"},
                {"role": "tool", "name": "get_forecast_presentation", "output": "[1]"},
                {"role": "assistant", "text": "Demand peaks Dec 21-28."},
            ]
        )
    )
    assert report.findings == ()
    assert report.skipped == {"date": 1}


def test_a_numeric_range_checks_both_ends_against_the_tool_result():
    labels = _labels(
        [
            {"role": "user", "text": "Range?"},
            {
                "role": "tool",
                "name": "get_forecast_presentation",
                "output": "[100, 120, 130]",
            },
            {"role": "assistant", "text": "Between 100-120 units."},
        ]
    )
    assert labels == {
        "100": ("from_tool", "get_forecast_presentation"),
        "120": ("from_tool", "get_forecast_presentation"),
    }


def test_a_bare_tool_name_drops_the_mcp_server_prefix():
    assert (
        events.bare_tool_name("mcp__Forecast_Anything__get_forecast_presentation")
        == "get_forecast_presentation"
    )
    assert events.bare_tool_name("Bash") == "Bash"
    forecast = events.forecast_tool_names()
    assert "get_forecast_presentation" in forecast
    assert "Bash" not in forecast
    assert "search_threads" not in forecast


def test_a_number_only_in_another_tool_is_from_other_tool_and_names_it():
    report = checker.check(_fixture("other_tool_total.json"))
    labels = {f.text: (f.label, f.source) for f in report.findings}
    assert labels == {"37": ("from_other_tool", "Bash")}
    assert report.counts["unexplained"] == 0
    assert "The total is 37." in report.findings[0].context


def test_a_forecast_tool_number_wins_over_another_tool_with_the_same_number():
    labels = _labels(
        [
            {"role": "user", "text": "Total?"},
            {"role": "tool", "name": "Bash", "output": "[37]"},
            {
                "role": "tool",
                "name": "mcp__Forecast_Anything__get_forecast_presentation",
                "output": "[37]",
            },
            {"role": "assistant", "text": "The total is 37."},
        ]
    )
    assert labels["37"] == ("from_tool", "get_forecast_presentation")


def test_a_user_number_wins_over_another_tool_with_the_same_number():
    labels = _labels(
        [
            {"role": "user", "text": "Use 37 days."},
            {"role": "tool", "name": "Bash", "output": "[37]"},
            {"role": "assistant", "text": "Over 37 days."},
        ]
    )
    assert labels["37"] == ("from_user", "user")


def test_fail_on_unexplained_also_fails_on_a_number_from_another_tool(capsys):
    assert checker.main([str(FIXTURES / "other_tool_total.json")]) == 0
    capsys.readouterr()
    assert (
        checker.main([str(FIXTURES / "other_tool_total.json"), "--fail-on-unexplained"])
        == 1
    )


def test_a_faithful_answer_has_no_unexplained_number():
    report = checker.check(_fixture("faithful_answer.json"))
    assert report.counts["unexplained"] == 0
    assert report.counts["from_tool"] == 6
    labels = _labels(json.loads((FIXTURES / "faithful_answer.json").read_text()))
    assert labels["1,806,858"] == ("from_tool", "get_forecast_presentation")
    assert labels["1.43M"][0] == "from_tool"
    assert labels["12.5%"][0] == "from_tool"
    assert labels["-3.2"][0] == "from_tool"


def test_invented_total_average_and_percentage_are_unexplained():
    report = checker.check(_fixture("invented_total.json"))
    unexplained = [f.text for f in report.findings if f.label == "unexplained"]
    assert unexplained == ["37", "12.33", "25%"]
    assert all(f.context for f in report.findings)
    # Context is cut at word boundaries, never in the middle of a word.
    assert report.findings[2].context.startswith("The total is 37")


def test_invented_numbers_stay_unexplained_when_the_tool_has_other_values():
    rows = [
        {"role": "user", "text": "Total and average?"},
        {"role": "tool", "name": "get_forecast_presentation", "output": "[10, 12, 15]"},
        {"role": "assistant", "text": "Total 37, average 12.33, growth 25%."},
    ]
    assert {label for label, _ in _labels(rows).values()} == {"unexplained"}


def test_a_number_the_user_wrote_is_from_user():
    labels = _labels(
        [
            {"role": "user", "text": "Use a 30-day horizon."},
            {"role": "tool", "name": "get_forecast_presentation", "output": "[2.5]"},
            {"role": "assistant", "text": "Over 30 days the peak is 2.5."},
        ]
    )
    assert labels["30"] == ("from_user", "user")
    assert labels["2.5"] == ("from_tool", "get_forecast_presentation")


def test_a_number_equal_to_an_existing_one_passes_by_design():
    # The stated limit: a wrong total that happens to equal a tool value is from_tool.
    labels = _labels(
        [
            {"role": "user", "text": "Total?"},
            {"role": "tool", "name": "get_forecast_presentation", "output": "[37]"},
            {"role": "assistant", "text": "The total is 37."},
        ]
    )
    assert labels["37"] == ("from_tool", "get_forecast_presentation")


def test_only_the_text_after_the_last_tool_result_is_the_final_answer():
    report = checker.check(
        events.events_from_list(
            [
                {"role": "user", "text": "Forecast?"},
                {"role": "assistant", "text": "I expect 999 units."},
                {
                    "role": "tool",
                    "name": "get_forecast_presentation",
                    "output": "[2.5]",
                },
                {"role": "assistant", "text": "The peak is 2.5 units."},
            ]
        )
    )
    assert [f.text for f in report.findings] == ["2.5"]


def test_an_answer_is_required():
    with pytest.raises(ValueError, match="no assistant answer"):
        checker.check(
            events.events_from_list(
                [
                    {"role": "user", "text": "Forecast?"},
                    {
                        "role": "tool",
                        "name": "get_forecast_presentation",
                        "output": "[2.5]",
                    },
                ]
            )
        )


def test_claude_code_transcript_ignores_side_tasks_and_harness_blocks():
    report = checker.check(_fixture("claude_code_session.jsonl"))
    labels = {f.text: f.label for f in report.findings}
    assert labels == {
        "48.7": "from_tool",
        "17": "unexplained",
        "1234": "unexplained",
    }


def test_skipped_spans_are_counted_once_each():
    report = checker.check(
        events.events_from_list(
            [
                {"role": "user", "text": "Dates?"},
                {"role": "tool", "name": "get_forecast_presentation", "output": "[1]"},
                {"role": "assistant", "text": "1. Done on 2026-12-20 with 1.0.0."},
            ]
        )
    )
    assert report.skipped == {"list": 1, "date": 1, "identifier": 1}


def test_a_huge_exponent_and_long_digit_run_do_not_crash_the_check():
    # Hashes and ids in real transcripts contain tokens such as 1e999999.
    report = checker.check(
        events.events_from_list(
            [
                {"role": "user", "text": "Hash?"},
                {
                    "role": "tool",
                    "name": "get_forecast_presentation",
                    "output": "[" + "9" * 300 + "]",
                },
                {
                    "role": "assistant",
                    "text": "Hash 1e999999 and 1234567890123456789012345.",
                },
            ]
        )
    )
    assert report.counts["from_tool"] == 0
    assert report.counts["unexplained"] == 1
    assert report.skipped.get("identifier", 0) == 1


def test_command_line_reports_json_and_fails_on_unexplained(capsys):
    assert checker.main([str(FIXTURES / "faithful_answer.json")]) == 0
    capsys.readouterr()
    assert checker.main([str(FIXTURES / "invented_total.json")]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["counts"]["unexplained"] == 3
    assert payload["skipped_identifiers"] == []
    assert (
        checker.main([str(FIXTURES / "invented_total.json"), "--fail-on-unexplained"])
        == 1
    )


def test_command_line_rejects_a_file_that_is_not_a_conversation(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"not": "a list"}', encoding="utf-8")
    assert checker.main([str(bad)]) == 2
    assert "expected a JSON list" in capsys.readouterr().err


def test_quantile_levels_are_tool_values_and_other_keys_are_not():
    values = events.tool_values(
        '{"quantiles": {"0.1": [5], "0.9": [15]}, "window_30": 4, "counts": {"7": 3}}'
    )
    assert Decimal("0.1") in values
    assert Decimal("0.9") in values
    assert Decimal(5) in values and Decimal(15) in values and Decimal(4) in values
    assert Decimal(30) not in values  # a key that is not a quantile level
    assert Decimal(7) not in values  # a numeric key outside "quantiles"


def test_a_percentage_band_matches_the_quantile_levels():
    labels = _labels(
        [
            {"role": "user", "text": "Band?"},
            {
                "role": "tool",
                "name": "get_forecast_presentation",
                "output": '{"quantiles": {"0.1": 3, "0.9": 9}}',
            },
            {"role": "assistant", "text": "The 10%\u201390% band runs from 3 to 9."},
        ]
    )
    assert labels["10%"] == ("from_tool", "get_forecast_presentation")
    assert labels["90%"] == ("from_tool", "get_forecast_presentation")


def test_a_short_iso_date_in_the_answer_is_skipped_and_the_fixture_is_clean():
    report = checker.check(_fixture("quantiles_and_short_dates.json"))
    assert report.counts["unexplained"] == 0
    assert report.skipped.get("date", 0) == 1
    assert "12-22" not in {f.text for f in report.findings}
