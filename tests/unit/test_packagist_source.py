"""Packagist installs: parallel lists, leading zeros and refused payloads."""

from datetime import date

import pytest

from forecast_anything.connectors import public
from forecast_anything.contracts import DomainError, PublicSourceRequest

TODAY = date(2026, 10, 24)
NAME = "acme/widgets"


def spec(target=NAME, **extra):
    return public.public_source_spec(
        PublicSourceRequest(
            source_id="series", provider="packagist_downloads", target=target, **extra
        )
    )


def payload(labels, values, name=NAME):
    return {"labels": labels, "values": {name: values}, "average": "daily"}


@pytest.fixture
def serve(monkeypatch):
    calls = []

    def use(answer):
        def fetch(url):
            calls.append(url)
            return answer

        monkeypatch.setattr(public, "fetch_json", fetch)
        return calls

    monkeypatch.setattr(public, "_today", lambda: TODAY)
    return use


def test_target_is_lowercase_and_history_starts_with_the_first_counts(serve):
    calls = serve(payload([], []))
    built = spec(" Acme/Widgets ", start=date(2001, 1, 1))
    assert built.mapping["series_id"] == {"constant": f"packagist_downloads/{NAME}"}
    assert built.mapping["unit"] == {"constant": "downloads"}
    assert public.load_public_series(built) == ()
    assert calls == [
        "https://packagist.org/packages/acme/widgets/stats/all.json"
        "?average=daily&from=2012-04-13"
    ]


@pytest.mark.parametrize(
    "target",
    [
        "laravel",
        "a/b/c",
        "../x",
        "a/..",
        "a b/c",
        "-a/b",
        "a/b-",
        "a/b?x=1",
        "\u212a/b",
    ],
)
def test_targets_outside_the_grammar_are_refused(target):
    with pytest.raises(DomainError) as error:
        spec(target)
    assert error.value.code == "invalid_public_target"
    assert error.value.details == {"provider": "packagist_downloads"}


def test_leading_zeros_are_dropped_and_later_zeros_are_kept(serve):
    days = [f"2026-10-{n}" for n in range(16, 25)]
    serve(payload(days, [0, 0, 5, 0, 7, 0, 0, 0, 9], "Acme/Widgets"))
    rows = public.load_public_series(spec(start=date(2026, 10, 16)))
    assert [(row["date"][-2:], row["value"]) for row in rows] == [
        ("18", 5),
        ("19", 0),
        ("20", 7),
        ("21", 0),
        ("22", 0),
        ("23", 0),
    ]


def test_a_range_packagist_has_not_published_is_not_requested(serve):
    calls = serve(payload([], []))
    assert public.load_public_series(spec(start=date(2026, 10, 23))) == ()
    assert calls == []


@pytest.mark.parametrize(
    "answer",
    [
        [],
        {"labels": ["2026-10-20"]},
        {"labels": ["2026-10-20"], "values": [1]},
        payload(["2026-10-20"], [1], "acme/other"),
        payload(["2026-10-20", "2026-10-21"], [1]),
        payload(["2026-10-20"], [1, 2]),
        payload("2026-10-20", [1]),
        payload(["2026-10-20"], None),
        payload(["20 Oct"], [1]),
        payload(["2026-10-20"], [-1]),
        payload(["2026-10-20"], [1.5]),
        payload(["2026-10-20", "2026-10-21"], [1, True]),
        payload(["2026-10-20", "2026-10-20"], [1, 2]),
    ],
)
def test_unexpected_payloads_fail_the_whole_read(serve, answer):
    serve(answer)
    with pytest.raises(DomainError) as error:
        public.load_public_series(spec())
    assert error.value.code == "invalid_source_data"
