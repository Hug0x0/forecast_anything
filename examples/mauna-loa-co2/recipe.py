"""Prepare the NOAA Mauna Loa daily CO2 file and score two baselines on frozen origins.

The recipe downloads nothing. It reads a file already on disk and uses the same
source ingestion, runtime and baseline as the other examples.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from forecast_anything.contracts import GraphSpec, RunRecord, Snapshot, SourceSpec
from forecast_anything.providers.baseline import SeasonalNaiveProvider
from forecast_anything.runtime import Runtime
from forecast_anything.sources.profiling import ingest_source
from forecast_anything.store import Ledger
from forecast_anything.temporal import freeze

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "synthetic_raw.csv"
NODES = ("last_value", "weekly")
Rows = list[tuple[date, float | None]]


def load_manifest() -> dict[str, Any]:
    return json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))


def parse_raw(text: str) -> Rows:
    """Return every calendar day in the file's range; a day without a row is None."""
    values: dict[date, float] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        try:
            year, month, day, _decimal_date, mole_fraction = line.split(",")
            when = date(int(year), int(month), int(day))
            value = float(mole_fraction)
        except ValueError:
            raise ValueError(f"line {number}: expected five numeric columns") from None
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"line {number}: not a mole fraction")
        if when in values:
            raise ValueError(f"line {number}: repeated day {when}")
        values[when] = value
    if not values:
        raise ValueError("no observations")
    first, last = min(values), max(values)
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return [(day, values.get(day)) for day in days]


def write_normalized(rows: Rows, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("date", "value"))
        writer.writerows((day, "" if value is None else value) for day, value in rows)


def source_spec(path: Path, manifest: dict[str, Any]) -> SourceSpec:
    return SourceSpec(
        source_id="mauna_loa_co2",
        kind="csv",
        location=str(path.resolve()),
        refresh_seconds=86400,
        mapping=manifest["mapping"],
    )


def origins(manifest: dict[str, Any], partition: str) -> list[datetime]:
    return [
        datetime.combine(date.fromisoformat(day), time(), UTC)
        for day in manifest["origins"][partition]
    ]


def snapshot_at(
    spec: SourceSpec, manifest: dict[str, Any], as_of: datetime
) -> Snapshot:
    """Ingest up to an origin, then freeze again with the recipe's assumptions."""
    snapshot = ingest_source(spec, as_of)
    return freeze(
        snapshot.observations,
        as_of,
        (*snapshot.assumptions, *manifest["assumptions"]),
    )


def run_origin(
    graph: GraphSpec, spec: SourceSpec, snapshot: Snapshot, database: Path
) -> RunRecord:
    def clock() -> datetime:
        return snapshot.as_of

    runtime = Runtime(
        Ledger(database, clock=clock),
        {"seasonal_naive": SeasonalNaiveProvider(1)},
        {},
        clock,
    )
    key = f"co2-{snapshot.snapshot_id}"
    return runtime.run(graph, {spec.source_id: snapshot}, snapshot.as_of, key)


def absolute_errors(
    run: RunRecord, node: str, as_of: datetime, actual: dict[date, float | None]
) -> list[float]:
    """Errors on observed days that start at or after the origin."""
    result = run.results[node]
    return [
        abs(point - value)
        for when, point in zip(result.timestamps, result.point[0], strict=True)
        if when >= as_of and (value := actual.get(when.date())) is not None
    ]


def score(raw: Path, database: Path, partition: str) -> dict[str, Any]:
    manifest = load_manifest()
    content = raw.read_bytes()
    rows = parse_raw(content.decode("utf-8"))
    actual = dict(rows)
    normalized = database.with_suffix(".observations.csv")
    write_normalized(rows, normalized)
    spec = source_spec(normalized, manifest)
    graph = GraphSpec.model_validate_json((HERE / "graph.json").read_text("utf-8"))
    errors: dict[str, list[float]] = {node: [] for node in NODES}
    scored, excluded = [], []
    for as_of in origins(manifest, partition):
        run = run_origin(graph, spec, snapshot_at(spec, manifest, as_of), database)
        found = (
            {node: absolute_errors(run, node, as_of, actual) for node in NODES}
            if run.state == "completed"
            else {}
        )
        # Both baselines are scored on the same origins, or neither is.
        if not found or not all(found.values()):
            excluded.append(as_of.date().isoformat())
            continue
        scored.append(as_of.date().isoformat())
        for node in NODES:
            errors[node].extend(found[node])
    return {
        "partition": partition,
        "raw_sha256": hashlib.sha256(content).hexdigest(),
        "scored_origins": scored,
        "excluded_origins": excluded,
        "scored_days": len(errors[NODES[0]]),
        "mae_ppm": {
            node: sum(items) / len(items) if items else None
            for node, items in errors.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=FIXTURE)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument(
        "--partition",
        choices=("exploration", "selection", "verification"),
        default="exploration",
    )
    args = parser.parse_args()
    report = score(args.raw, args.db, args.partition)
    if args.raw.resolve() == FIXTURE:
        report["warning"] = "synthetic fixture: these are not CO2 measurements"
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
