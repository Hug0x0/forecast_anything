"""A confirmed capture reports where every row read ended up."""

from datetime import UTC, date, datetime, timedelta

import pytest
from source_fixtures import AS_OF, MAPPING, csv_source

from forecast_anything.api.service import _stored_capture
from forecast_anything.contracts import CapturedValue, CaptureSummary
from forecast_anything.sources.capture import capture_confirmed_csv
from forecast_anything.sources.profiling import preview_csv


def _capture(tmp_path, text, mapping=MAPPING):
    source = csv_source(tmp_path, text=text, mapping=mapping)
    preview = preview_csv(source, AS_OF)
    return capture_confirmed_csv(source, preview.proposal_version, AS_OF)


def test_fifty_one_rows_are_each_counted_once(tmp_path):
    lines = ["date,published,edition,amount"]
    for i in range(39):
        day = date(2026, 1, 1) + timedelta(days=i)
        lines.append(f"{day},{day},a,{i + 1}")
    # An identical copy of the first visible row collapses into it.
    lines.append("2026-01-01,2026-01-01,a,1")
    for i in range(11):
        day = date(2026, 2, 9) + timedelta(days=i)
        lines.append(f"{day},2026-10-25,a,{100 + i}")

    _, snapshot, summary = _capture(tmp_path, "\n".join(lines) + "\n")

    assert (
        summary.rows_read,
        summary.stored,
        summary.not_yet_available,
        summary.collapsed,
    ) == (51, 39, 11, 1)
    assert len(snapshot.observations) == summary.stored
    assert summary.missing_values == 0
    assert summary.series_count == 1
    assert summary.first == CapturedValue(
        series_id="sales",
        event_time=datetime(2026, 1, 1, tzinfo=UTC),
        value=1,
        unit="count",
    )
    assert summary.last.event_time == datetime(2026, 2, 8, tzinfo=UTC)
    assert summary.last.value == 39


def test_superseded_revision_collapses_and_missing_values_are_counted(tmp_path):
    text = (
        "date,published,edition,amount\n"
        "2026-01-01,2026-01-02,a,10\n"
        "2026-01-01,2026-01-05,b,12\n"
        "2026-01-02,2026-01-03,a,\n"
    )

    _, snapshot, summary = _capture(tmp_path, text)

    assert (summary.rows_read, summary.stored, summary.collapsed) == (3, 2, 1)
    assert summary.not_yet_available == 0
    assert summary.missing_values == 1
    assert summary.first.value == 12
    assert summary.last.value is None
    assert [o.revision for o in snapshot.observations] == ["b", "a"]


def test_row_published_exactly_at_cutoff_is_stored_and_later_rows_are_not(tmp_path):
    text = (
        "date,published,edition,amount\n"
        "2026-10-23,2026-10-24,a,1\n"
        "2026-10-24,2026-10-25,a,2\n"
    )

    _, snapshot, summary = _capture(tmp_path, text)

    assert (summary.rows_read, summary.stored, summary.not_yet_available) == (2, 1, 1)
    assert summary.collapsed == 0
    assert [o.value for o in snapshot.observations] == [1]


def test_each_series_is_counted_and_first_and_last_are_by_date(tmp_path):
    text = (
        "date,published,edition,store,amount\n"
        "2026-01-01,2026-01-01,a,north,1\n"
        "2026-01-01,2026-01-01,a,south,5\n"
        "2026-01-02,2026-01-02,a,north,\n"
    )
    mapping = {**MAPPING, "series_id": "store"}

    _, _, summary = _capture(tmp_path, text, mapping=mapping)

    assert (summary.rows_read, summary.stored, summary.series_count) == (3, 3, 2)
    assert summary.first.series_id == "north"
    assert summary.first.value == 1
    assert summary.last.series_id == "north"
    assert summary.last.event_time == datetime(2026, 1, 2, tzinfo=UTC)
    assert summary.last.value is None


def test_nothing_stored_has_no_first_or_last_value(tmp_path):
    text = "date,published,edition,amount\n2026-10-25,2026-10-25,a,1\n"

    _, snapshot, summary = _capture(tmp_path, text)

    assert snapshot.observations == ()
    assert (summary.stored, summary.not_yet_available) == (0, 1)
    assert summary.first is None and summary.last is None


def test_summary_rejects_counts_that_do_not_add_up():
    with pytest.raises(ValueError, match="do not add up"):
        CaptureSummary(
            rows_read=51,
            stored=39,
            not_yet_available=11,
            collapsed=0,
            missing_values=0,
            series_count=1,
            first=None,
            last=None,
        )


def test_job_confirmed_before_summaries_replays_as_null():
    assert _stored_capture({"kind": "discovery_templates"}) is None
    stored = {"capture": None}
    assert _stored_capture(stored) is None
