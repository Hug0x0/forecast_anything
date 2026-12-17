"""Named public series: fixed specs, bounded fetches and honest availability."""

from datetime import UTC, date, datetime, timedelta

import pytest

from forecast_anything.connectors import public
from forecast_anything.contracts import DomainError, PublicSourceRequest
from forecast_anything.sources.profiling import ingest_source, inspect_source

TODAY = date(2026, 10, 24)


def request(provider="npm_downloads", target="react", **extra):
    return PublicSourceRequest(
        source_id="series", provider=provider, target=target, **extra
    )


def npm_payload(url):
    start, end = url.split("/range/")[1].split("/")[0].split(":")
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return {"downloads": [{"day": f"{d}", "downloads": d.day} for d in days]}


@pytest.fixture
def network(monkeypatch):
    calls = []

    def fetch(url):
        calls.append(url)
        if "api.npmjs.org" in url:
            return npm_payload(url)
        if "pypistats.org" in url:
            return {
                "data": [
                    {"category": "with_mirrors", "date": "2026-10-20", "downloads": 9},
                    {
                        "category": "without_mirrors",
                        "date": "2026-10-21",
                        "downloads": 5,
                    },
                    {
                        "category": "without_mirrors",
                        "date": "2026-10-20",
                        "downloads": 4,
                    },
                ]
            }
        if "/unique-devices/" in url:
            return {
                "items": [
                    {"timestamp": "20261022", "devices": 0},
                    {"timestamp": "20261020", "devices": 12},
                    {"timestamp": "20261019", "devices": 30},
                    {"timestamp": "20261024", "devices": 40},
                ]
            }
        return {
            "items": [
                {"timestamp": "2026102000", "views": 7},
                {"timestamp": "2026102100", "views": 8},
            ]
        }

    monkeypatch.setattr(public, "fetch_json", fetch)
    monkeypatch.setattr(public, "_today", lambda: TODAY)
    return calls


def test_spec_is_canonical_and_its_mapping_is_fixed_by_the_core(network):
    spec = public.public_source_spec(request("pypi_downloads", " Zope.Interface_x "))
    assert spec.kind == "public" and spec.secret_ref is None
    assert spec.location == (
        '{"provider":"pypi_downloads","start":null,"target":"zope-interface-x"}'
    )
    assert spec.mapping["available_at"] == {"column": "date", "delay": "2d"}
    assert spec.mapping["series_id"] == {"constant": "pypi_downloads/zope-interface-x"}
    wiki = public.public_source_spec(
        request("wikipedia_pageviews", "en:christmas carol")
    )
    assert '"target":"en:Christmas_carol"' in wiki.location
    assert f'"start":"{TODAY - timedelta(days=730)}"' in wiki.location
    old = public.public_source_spec(request(start=date(2001, 1, 1)))
    assert '"start":"2015-01-10"' in old.location
    assert network == []


@pytest.mark.parametrize(
    ("provider", "target"),
    [
        ("npm_downloads", "React"),
        ("npm_downloads", "../etc/passwd"),
        ("npm_downloads", "a b"),
        ("pypi_downloads", "-bad"),
        ("wikipedia_pageviews", "Christmas"),
        ("wikipedia_pageviews", "en:A|B"),
        ("wikipedia_pageviews", "en:  "),
        ("unique_devices", "en:Christmas"),
        ("unique_devices", "Christmas"),
        ("unique_devices", "it.wikipedia.org"),
        ("unique_devices", "en/other"),
        ("unique_devices", "e1"),
        ("unique_devices", "  "),
    ],
)
def test_targets_outside_each_provider_grammar_are_refused(provider, target):
    with pytest.raises(DomainError) as error:
        public.public_source_spec(request(provider, target))
    assert error.value.code == "invalid_public_target"


def test_future_start_is_refused(network):
    with pytest.raises(DomainError):
        public.public_source_spec(request(start=TODAY + timedelta(days=1)))


def test_npm_history_is_read_in_bounded_chunks_up_to_yesterday(network):
    spec = public.public_source_spec(request(start=TODAY - timedelta(days=1200)))
    rows = public.load_public_series(spec)
    # Each chunk reads the registry-wide total, then the package.
    assert len(network) == 6
    assert all(url.startswith("https://api.npmjs.org/") for url in network)
    assert [url.endswith("/react") for url in network] == [False, True] * 3
    assert rows[0]["date"] == f"{TODAY - timedelta(days=1200)}"
    assert rows[-1]["date"] == f"{TODAY - timedelta(days=1)}"
    assert len(rows) == 1200
    assert public.load_public_series(spec, limit=2) == rows[:2]


def test_npm_outage_days_are_missing_not_zero(network, monkeypatch):
    outage = TODAY - timedelta(days=4)
    quiet = TODAY - timedelta(days=3)
    # npm also reports a zero registry total on days packages were counted.
    gap = TODAY - timedelta(days=2)

    def fetch(url):
        network.append(url)
        payload = npm_payload(url)
        for item in payload["downloads"]:
            day = date.fromisoformat(item["day"])
            # Outage: both zero. Quiet day: only the package is zero, a real
            # measurement. Gap: only the registry total is zero, and the
            # package's own count must survive.
            package = url.endswith("/react")
            if (
                day == outage
                or (day == quiet and package)
                or (day == gap and not package)
            ):
                item["downloads"] = 0
        return payload

    monkeypatch.setattr(public, "fetch_json", fetch)
    spec = public.public_source_spec(request(start=TODAY - timedelta(days=5)))
    rows = {row["date"]: row["value"] for row in public.load_public_series(spec)}
    assert rows[f"{outage}"] == ""
    assert rows[f"{quiet}"] == 0
    assert rows[f"{gap}"] == gap.day
    as_of = datetime.combine(TODAY, datetime.min.time(), UTC)
    snapshot = ingest_source(spec, as_of)
    by_day = {o.event_time.date(): o.value for o in snapshot.observations}
    assert by_day[outage] is None
    assert by_day[quiet] == 0
    assert any("counter outage" in a for a in public.public_assumptions(spec))


def test_pypi_keeps_mirror_free_days_in_date_order(network):
    rows = public.load_public_series(
        public.public_source_spec(request("pypi_downloads", "requests"))
    )
    assert rows == (
        {"date": "2026-10-20", "value": 4},
        {"date": "2026-10-21", "value": 5},
    )


def test_wikipedia_titles_are_path_encoded(network):
    spec = public.public_source_spec(
        request("wikipedia_pageviews", "en:AC/DC?x=1", start=date(2026, 10, 1))
    )
    public.load_public_series(spec)
    assert "/user/AC%2FDC%3Fx%3D1/daily/2026100100/2026102300" in network[0]


def test_unique_devices_uses_the_edition_and_preserves_gaps_and_zeros(network):
    spec = public.public_source_spec(
        request("unique_devices", " IT ", start=date(2026, 10, 20))
    )
    assert spec.mapping["series_id"] == {"constant": "unique_devices/it"}
    assert spec.mapping["unit"] == {"constant": "devices"}
    assert public.load_public_series(spec) == (
        {"date": "2026-10-20", "value": 12},
        {"date": "2026-10-22", "value": 0},
    )
    assert network == [
        "https://wikimedia.org/api/rest_v1/metrics/unique-devices/"
        "it.wikipedia.org/all-sites/daily/20261020/20261023"
    ]


def test_unique_devices_clamps_history_and_skips_incomplete_days(network):
    old = public.public_source_spec(
        request("unique_devices", "zh-yue", start=date(2010, 1, 1))
    )
    public.load_public_series(old)
    assert network[0].endswith(
        "/zh-yue.wikipedia.org/all-sites/daily/20151217/20261023"
    )
    today = public.public_source_spec(request("unique_devices", "it", start=TODAY))
    assert public.load_public_series(today) == ()
    assert len(network) == 1


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"items": {}},
        {"items": [None]},
        {"items": [{"timestamp": "2026102000", "devices": 2}]},
        {"items": [{"timestamp": "20260230", "devices": 2}]},
        {"items": [{"timestamp": "20261020", "views": 2}]},
        {"items": [{"timestamp": "20261020", "devices": True}]},
        {
            "items": [
                {"timestamp": "20261020", "devices": 1},
                {"timestamp": "20261021", "devices": -1},
            ]
        },
        {
            "items": [
                {"timestamp": "20261020", "devices": 1},
                {"timestamp": "20261020", "devices": 2},
            ]
        },
    ],
)
def test_unique_devices_rejects_bad_payloads_and_conflicting_counts(
    network, monkeypatch, payload
):
    monkeypatch.setattr(public, "fetch_json", lambda url: payload)
    spec = public.public_source_spec(request("unique_devices", "en"))
    with pytest.raises(DomainError) as error:
        public.load_public_series(spec)
    assert error.value.code == "invalid_source_data"


@pytest.mark.parametrize(
    "change",
    [
        {"mapping": {"available_at": {"column": "date", "delay": "1h"}}},
        {"location": '{"provider":"npm_downloads","start":null,"target":"react"} '},
        {"location": '{"provider":"npm_downloads","start":null,"target":"React"}'},
        {"location": '{"provider":"http","start":null,"target":"x"}'},
        {"secret_ref": "token"},
    ],
)
def test_specs_the_core_did_not_build_are_refused(network, change):
    spec = public.public_source_spec(request())
    if "mapping" in change:
        change = {"mapping": {**spec.mapping, **change["mapping"]}}
    with pytest.raises(DomainError) as error:
        public.load_public_series(spec.model_copy(update=change))
    assert error.value.code in {"invalid_source_mapping", "source_unavailable"}
    assert network == []


@pytest.mark.parametrize(
    "payload",
    [
        {"downloads": [{"day": "2026-10-20", "downloads": -1}]},
        {"downloads": [{"day": "2026-10-20", "downloads": 1.5}]},
        {"downloads": [{"day": "20 Oct", "downloads": 1}]},
        {"downloads": [{"day": "2026-10-20", "downloads": True}]},
        {"downloads": "many"},
        [],
    ],
)
def test_unexpected_payloads_fail_without_partial_rows(monkeypatch, payload):
    monkeypatch.setattr(public, "fetch_json", lambda url: payload)
    monkeypatch.setattr(public, "_today", lambda: TODAY)
    spec = public.public_source_spec(request(start=TODAY - timedelta(days=3)))
    with pytest.raises(DomainError) as error:
        public.load_public_series(spec)
    assert error.value.code == "invalid_source_data"


def test_conflicting_duplicate_days_are_refused(monkeypatch):
    rows = [
        {"day": "2026-10-20", "downloads": 1},
        {"day": "2026-10-20", "downloads": 2},
    ]
    monkeypatch.setattr(public, "fetch_json", lambda url: {"downloads": rows})
    monkeypatch.setattr(public, "_today", lambda: TODAY)
    spec = public.public_source_spec(request(start=TODAY - timedelta(days=3)))
    with pytest.raises(DomainError):
        public.load_public_series(spec)


@pytest.mark.parametrize(
    "url",
    [
        "http://api.npmjs.org/downloads/range/a:b/react",
        "https://example.com/downloads",
        "https://api.npmjs.org.example.com/x",
    ],
)
def test_fetch_only_reaches_allowlisted_https_hosts(url):
    with pytest.raises(DomainError) as error:
        public.fetch_json(url)
    assert error.value.details == {"reason": "invalid_location"}


def test_snapshot_uses_each_day_only_a_day_after_it_closes(network):
    spec = public.public_source_spec(request(start=TODAY - timedelta(days=10)))
    as_of = datetime(2026, 10, 24, 12, tzinfo=UTC)
    snapshot = ingest_source(spec, as_of)
    days = [row.event_time.date() for row in snapshot.observations]
    # The 23rd closes at midnight on the 24th and is usable only on the 25th.
    assert days[-1] == date(2026, 10, 22)
    assert days[0] == TODAY - timedelta(days=10)
    last = snapshot.observations[-1]
    assert last.available_at == datetime(2026, 10, 24, tzinfo=UTC)
    assert (last.series_id, last.unit, last.revision) == (
        "npm_downloads/react",
        "downloads",
        "published",
    )
    assert any("earlier vintages" in item for item in snapshot.assumptions)
    assert any("automated installs" in item for item in snapshot.assumptions)


def test_profile_is_fully_resolved_and_states_the_assumptions(network):
    profile = inspect_source(
        public.public_source_spec(request("wikipedia_pageviews", "en:Christmas"))
    )
    assert profile.unresolved == ()
    assert set(profile.fields) == {"date", "value"}
    assert any("human readers" in item for item in profile.assumptions)
