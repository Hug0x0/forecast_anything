"""Pre-registered public-series demo protocol (benchmarks/public-series-protocol.md).

Run from the repository root, one step at a time:

  fetch        network: download each new series once into raw/, sequentially
  import-seen  local: copy the three series already seen in the earlier demo
  run          offline: score every series from raw/ with the pre-registered settings
  report       offline: write summary.json and table.md from results/

Everything is written under .local/demo-series/, which git ignores. The constants
below are the pre-registered protocol; change them only with a new pre-registration.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import mock

from forecast_anything.backtesting.planning import prepare_backtest
from forecast_anything.backtesting.runner import execute_backtest
from forecast_anything.backtesting.store import BacktestStore
from forecast_anything.connectors import public
from forecast_anything.connectors.public import public_assumptions, public_source_spec
from forecast_anything.contracts import (
    BacktestSettings,
    DomainError,
    ForecastSelection,
    PublicSourceRequest,
)
from forecast_anything.providers.baseline import SeasonalNaiveProvider
from forecast_anything.providers.configuration import pinned_timestral_provider
from forecast_anything.runtime import Runtime
from forecast_anything.sources import reading
from forecast_anything.sources.catalog import SourceRevision, source_revision
from forecast_anything.sources.profiling import read_observations
from forecast_anything.store import Ledger

ROOT = Path(__file__).resolve().parents[1] / ".local" / "demo-series"
RAW = ROOT / "raw"
RESULTS = ROOT / "results"
LEDGERS = ROOT / "ledgers"
CAPTURED_AT = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
HISTORY_START = date(2024, 12, 1)
HORIZON = 7
COMPARATOR_PERIOD = 7
MAX_ORIGINS = 50
MIN_EVALUATED = 6
COVERAGE_BAND = (0.70, 0.90)
PAUSE_SECONDS = 3.0
MODEL = "timestral"
BASELINE = "seasonal_naive"

# slug, provider, target. Order and names are the pre-registered candidate list.
CANDIDATES = (
    ("npm_react", "npm_downloads", "react"),
    ("npm_typescript", "npm_downloads", "typescript"),
    ("npm_vite", "npm_downloads", "vite"),
    ("npm_express", "npm_downloads", "express"),
    ("npm_next", "npm_downloads", "next"),
    ("npm_vue", "npm_downloads", "vue"),
    ("npm_axios", "npm_downloads", "axios"),
    ("npm_jest", "npm_downloads", "jest"),
    ("npm_eslint", "npm_downloads", "eslint"),
    ("pypi_requests", "pypi_downloads", "requests"),
    ("pypi_numpy", "pypi_downloads", "numpy"),
    ("pypi_pandas", "pypi_downloads", "pandas"),
    ("pypi_boto3", "pypi_downloads", "boto3"),
    ("pypi_pytest", "pypi_downloads", "pytest"),
    ("pypi_django", "pypi_downloads", "django"),
    ("pypi_flask", "pypi_downloads", "flask"),
    ("pypi_scipy", "pypi_downloads", "scipy"),
    ("wiki_christmas", "wikipedia_pageviews", "en:Christmas"),
    ("wiki_halloween", "wikipedia_pageviews", "en:Halloween"),
    ("wiki_super_bowl", "wikipedia_pageviews", "en:Super_Bowl"),
    ("wiki_black_friday", "wikipedia_pageviews", "en:Black_Friday"),
    ("wiki_thanksgiving", "wikipedia_pageviews", "en:Thanksgiving"),
    ("wiki_easter", "wikipedia_pageviews", "en:Easter"),
    ("wiki_fourth_of_july", "wikipedia_pageviews", "en:Fourth_of_July"),
    ("wiki_income_tax_us", "wikipedia_pageviews", "en:Income_tax_in_the_United_States"),
)

# Series already seen in the earlier demo: slug -> source_id used there.
SEEN = {
    "npm_react": "react",
    "pypi_requests": "requests",
    "wiki_christmas": "christmas",
}


def spec_for(slug, provider, target):
    start = None if provider == "pypi_downloads" else HISTORY_START
    return public_source_spec(
        PublicSourceRequest(
            source_id=slug, provider=provider, target=target, start=start
        )
    )


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def append_request_log(entry: dict) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "requests.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def fetch(_args) -> int:
    original = public.fetch_json
    stop = False

    def paced(url):
        nonlocal stop
        time.sleep(PAUSE_SECONDS)
        entry = {"utc": datetime.now(UTC).isoformat(timespec="seconds"), "url": url}
        try:
            body = original(url)
        except DomainError as error:
            entry.update(status="error", code=error.code, details=error.details)
            append_request_log(entry)
            if error.details.get("reason") == "rate_limited":
                stop = True
            raise
        entry.update(status="ok")
        append_request_log(entry)
        return body

    for slug, provider, target in CANDIDATES:
        if slug in SEEN or (RAW / f"{slug}.json").exists():
            continue
        if stop:
            print(f"{slug}: skipped after a rate limit; nothing else is requested")
            continue
        spec = spec_for(slug, provider, target)
        try:
            with mock.patch.object(public, "fetch_json", paced):
                rows = public.load_public_series(spec)
            payload = {
                "slug": slug,
                "provider": provider,
                "target": target,
                "start": spec.location and json.loads(spec.location)["start"],
                "status": "ok",
                "fetch": "live",
                "fetched_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "rows": [{"date": row["date"], "value": row["value"]} for row in rows],
            }
            print(f"{slug}: {len(rows)} daily rows")
        except DomainError as error:
            payload = {
                "slug": slug,
                "provider": provider,
                "target": target,
                "status": "failed",
                "code": error.code,
                "details": error.details,
            }
            print(f"{slug}: failed with {error.code} {error.details}")
        write_json(RAW / f"{slug}.json", payload)
    return 0


def import_seen(args) -> int:
    seen_dir = Path(args.seen_dir)
    for slug, source_id in SEEN.items():
        plan_id = f"demo-{source_id}-seasonal"
        store = BacktestStore(Ledger(seen_dir / f"{source_id}-seasonal.sqlite"))
        plan = store.get_plan(plan_id)
        rows = [
            {"date": item.event_time.date().isoformat(), "value": int(item.value)}
            for item in plan.archive.observations
        ]
        _, _, target = next(item for item in CANDIDATES if item[0] == slug)
        write_json(
            RAW / f"{slug}.json",
            {
                "slug": slug,
                "provider": next(item[1] for item in CANDIDATES if item[0] == slug),
                "target": target,
                "status": "ok",
                "fetch": "earlier_demo_ledger",
                "source_plan": plan_id,
                "note": "Copied from the local ledger of the earlier demo; no new request.",
                "rows": rows,
            },
        )
        print(f"{slug}: {len(rows)} rows copied from {plan_id}")
    return 0


def replay_observations(spec, rows):
    """Map cached rows with the product's own mapping, without any network call."""

    def cached(_spec, limit=None):
        return tuple(rows) if limit is None else tuple(rows)[:limit]

    with mock.patch.object(reading, "load_public_series", cached):
        return read_observations(spec, max_rows=100000)


def all_outcomes(store, backtest_id):
    outcomes, offset = [], 0
    while True:
        page = store.list_origins(backtest_id, offset=offset, limit=50)
        outcomes.extend(page.origins)
        if page.next_offset is None:
            return outcomes
        offset = page.next_offset


def coverage(runtime, outcomes, values):
    """Cells inside the model's own 0.1-0.9 band, or None when it is not evaluable."""
    inside = total = 0
    for origin in outcomes:
        if origin.status != "evaluated":
            continue
        model = runtime.ledger.get_run(origin.run_id).results["model"]
        quantiles = model.quantiles or {}
        if "0.1" not in quantiles or "0.9" not in quantiles:
            return None
        for index, stamp in enumerate(model.timestamps):
            if origin.target_start <= stamp <= origin.target_end:
                low = quantiles["0.1"][0][index]
                high = quantiles["0.9"][0][index]
                total += 1
                inside += low <= values[stamp] <= high
    return inside, total


def verdict(partitions, rate):
    reasons = []
    for score in partitions:
        if score["relative_mae"] is None:
            reasons.append(f"{score['partition']}: relative_mae undefined")
        elif score["relative_mae"] >= 1:
            reasons.append(f"{score['partition']}: relative_mae >= 1")
        if score["evaluated"] < MIN_EVALUATED:
            reasons.append(
                f"{score['partition']}: {score['evaluated']} evaluated < {MIN_EVALUATED}"
            )
    if rate is None:
        reasons.append("coverage not evaluable")
    elif not COVERAGE_BAND[0] <= rate <= COVERAGE_BAND[1]:
        reasons.append("coverage outside 70-90%")
    return reasons


def score(slug, revision, observations, providers) -> dict:
    LEDGERS.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(LEDGERS / f"{slug}.sqlite")
    runtime = Runtime(ledger, providers, {}, lambda: CAPTURED_AT)
    store = BacktestStore(ledger)
    selection = ForecastSelection(
        provider=MODEL,
        horizon=HORIZON,
        options={},
        baseline_period=COMPARATOR_PERIOD,
    )
    plan = prepare_backtest(
        f"protocol-{slug}",
        revision,
        observations,
        selection,
        BacktestSettings(max_origins_per_partition=MAX_ORIGINS),
        CAPTURED_AT,
        provider_contracts={
            name: providers[name].capabilities() for name in (MODEL, BASELINE)
        },
    )
    report = execute_backtest(runtime, store, plan, lease_guard=None)
    outcomes = all_outcomes(store, plan.backtest_id)
    values = {row.event_time: row.value for row in observations}
    cover = coverage(runtime, outcomes, values)
    rate = None if cover is None or cover[1] == 0 else cover[0] / cover[1]
    partitions = [
        {
            "partition": item.partition,
            "planned": item.planned,
            "evaluated": item.evaluated,
            "excluded": item.excluded,
            "failed": item.failed,
            "insufficient": item.insufficient,
            "matched_cells": item.matched_count,
            "model_mae": item.model_mae,
            "baseline_mae": item.baseline_mae,
            "relative_mae": item.relative_mae,
        }
        for item in report.partitions
    ]
    not_scored = Counter(
        f"{item.partition}:{item.status}:{item.reason_code}"
        for item in outcomes
        if item.status != "evaluated"
    )
    reasons = verdict(partitions, rate)
    return {
        "slug": slug,
        "status": "passed" if not reasons else "not passed",
        "reasons": reasons,
        "partitions": partitions,
        "coverage_inside": None if cover is None else cover[0],
        "coverage_cells": None if cover is None else cover[1],
        "coverage_rate": rate,
        "not_scored": dict(not_scored),
        "backtest_id": plan.backtest_id,
        "report_status": report.status,
    }


def run(_args) -> int:
    timestral = pinned_timestral_provider("28m")
    timestral.verify_cached_model()
    providers = {MODEL: timestral, BASELINE: SeasonalNaiveProvider(1)}
    for slug, provider, target in CANDIDATES:
        raw_path = RAW / f"{slug}.json"
        if not raw_path.exists():
            print(f"{slug}: no raw copy; not evaluable")
            continue
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        if raw["status"] != "ok":
            result = {
                "slug": slug,
                "status": "not passed",
                "reasons": [f"source failed: {raw.get('code')}"],
                "partitions": [],
            }
        else:
            spec = spec_for(slug, provider, target)
            rows = raw["rows"]
            observations = replay_observations(spec, rows)
            assumptions = public_assumptions(spec)
            revision = SourceRevision(
                revision=source_revision(spec, assumptions),
                spec=spec,
                assumptions=assumptions,
            )
            try:
                result = score(slug, revision, observations, providers)
            except DomainError as error:
                result = {
                    "slug": slug,
                    "status": "not passed",
                    "reasons": [f"backtest refused: {error.code}"],
                    "partitions": [],
                }
        write_json(RESULTS / f"{slug}.json", result)
        print(f"{slug}: {result['status']} {result['reasons']}", flush=True)
    return 0


def _relative(by_part, name) -> str:
    value = by_part.get(name, {}).get("relative_mae")
    return "n/a" if value is None else f"{value:.3f}"


def report(_args) -> int:
    rows = []
    for slug, _, _ in CANDIDATES:
        path = RESULTS / f"{slug}.json"
        rows.append(
            json.loads(path.read_text(encoding="utf-8"))
            if path.exists()
            else {"slug": slug, "status": "not passed", "reasons": ["no result"]}
        )
    passed = sum(item["status"] == "passed" for item in rows)
    write_json(
        ROOT / "summary.json", {"passed": passed, "total": len(rows), "series": rows}
    )
    lines = [
        "| Serie | Esito | rel. MAE esplorazione | selezione | finale | "
        "origini valutate E/S/F | copertura 80% | motivi |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for item in rows:
        by_part = {score["partition"]: score for score in item.get("partitions", [])}
        relative = [
            _relative(by_part, name) for name in ("exploration", "selection", "final")
        ]
        evaluated = "/".join(
            str(by_part.get(name, {}).get("evaluated", 0))
            for name in ("exploration", "selection", "final")
        )
        rate = item.get("coverage_rate")
        lines.append(
            f"| {item['slug']} | {item['status']} | {relative[0]} | {relative[1]} | "
            f"{relative[2]} | {evaluated} | "
            f"{'n/a' if rate is None else f'{rate:.1%}'} | "
            f"{'; '.join(item['reasons']) or '-'} |"
        )
    (ROOT / "table.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"passed {passed} of {len(rows)}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fetch").set_defaults(func=fetch)
    seen = sub.add_parser("import-seen")
    seen.add_argument("seen_dir", help="directory with the earlier demo ledgers")
    seen.set_defaults(func=import_seen)
    sub.add_parser("run").set_defaults(func=run)
    sub.add_parser("report").set_defaults(func=report)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
