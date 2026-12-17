"""``forecast-anything demo``: one honest backtest of a public series, no setup.

The run is in-process against a throwaway ledger and uses the same planning,
runner, coverage and presentation code as the product's public-series backtests.
After the backtest it issues one forecast from the latest published day, with the
same model, horizon and comparator the backtest just scored, so the receipt shows
what comes next and how far to trust it. Its only inputs are the public
connector's daily series and the pinned Timestral 28M model, which must already
be prepared. Nothing is downloaded silently.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import webbrowser
from argparse import Namespace
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from .backtesting.contracts import BacktestPlan, OriginOutcome
from .backtesting.coverage import (
    forecast_origins,
    interval_coverage_by_partition,
    scored_cells_reader,
)
from .backtesting.planning import build_forecast_graph, prepare_backtest
from .backtesting.runner import execute_backtest
from .backtesting.store import BacktestStore
from .connectors.public import load_public_series, public_source_spec
from .contracts import (
    BacktestForecastOrigin,
    BacktestSettings,
    DomainError,
    ForecastSelection,
    PublicSourceRequest,
    SourceSpec,
)
from .demo_receipt import VIEW_PATH, receipt_document, static_payload, terminal_receipt
from .downloads import downloads_folder, write_exclusive
from .presentations import present_backtest, summarize_backtest_records
from .presentations.backtest import BacktestPresentation
from .presentations.forecast import ForecastPresentation, present_run
from .providers.base import ForecastProvider
from .providers.baseline import SeasonalNaiveProvider
from .providers.configuration import (
    DEFAULT_TIMESTRAL_MODEL,
    configured_providers,
    pinned_timestral_provider,
)
from .providers.models import model_spec
from .runtime import Runtime
from .sources.catalog import SourceRevision, source_revision
from .sources.profiling import _observations_from_rows
from .sources.reading import source_assumptions
from .store import Ledger
from .temporal import freeze

# The pre-registered public-series protocol (scripts/public_demo_series.py): the
# selected model against a weekly seasonal comparator, seven-day horizon, and
# the most origins per partition that the contract allows.
BASELINE = "seasonal_naive"
HORIZON = 7
BASELINE_PERIOD = 7
MAX_ORIGINS = 50
PROGRESS_EVERY = 25
DEFAULT_SOURCE, DEFAULT_TARGET = "npm", "vite"

ConnectorProvider = Literal["npm_downloads", "pypi_downloads", "wikipedia_pageviews"]

# source -> (connector provider, noun for progress lines, expected target form)
SOURCES: dict[str, tuple[ConnectorProvider, str, str]] = {
    "npm": (
        "npm_downloads",
        "npm downloads",
        "an npm package name such as vite or @vue/cli",
    ),
    "pypi": (
        "pypi_downloads",
        "PyPI downloads",
        "a PyPI project name such as requests",
    ),
    "wikipedia": (
        "wikipedia_pageviews",
        "Wikipedia pageviews",
        "a Wikipedia article as language:Title, such as en:Christmas",
    ),
}


class DemoError(Exception):
    """A message for the person running the demo; never a traceback."""


@dataclass(frozen=True)
class DemoTarget:
    source: str
    name: str
    slug: str
    spec: SourceSpec

    @property
    def label(self) -> str:
        return f"{SOURCES[self.source][1].lower()} of {self.name}"

    @property
    def stem(self) -> str:
        return f"forecast-anything-demo-{self.slug}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64]


def demo_target(source: str | None, value: str | None) -> DemoTarget:
    """Validate one demo target with the connector's own rules; no network is read."""
    if source is None:
        source, value = DEFAULT_SOURCE, DEFAULT_TARGET
    provider, _, expected = SOURCES[source]
    try:
        probe = public_source_spec(
            PublicSourceRequest(source_id="demo", provider=provider, target=value or "")
        )
    except (DomainError, ValueError):
        raise DemoError(f"{value!r} is not {expected}.") from None
    # The connector's normalised name names the series, its receipt and its file.
    name = json.loads(probe.location)["target"]
    slug = _slug(f"{source}-{name}")
    spec = public_source_spec(
        PublicSourceRequest(source_id=slug, provider=provider, target=name)
    )
    return DemoTarget(source=source, name=name, slug=slug, spec=spec)


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _provider(model_id: str) -> Any:
    if model_id == "timestral":
        return pinned_timestral_provider(DEFAULT_TIMESTRAL_MODEL)
    return configured_providers()[model_id]


def choose_model(requested: str | None = None) -> tuple[str, ForecastProvider]:
    """Chronos-3 Small when ready, else Timestral 28M; never downloads or prepares.

    An explicit --model must be ready. timesfm_3 is never a demo model.
    """
    if requested is not None:
        if not model_spec(requested).can_be_default:
            raise DemoError(
                f"{requested} cannot be the demo model: its licence is non-commercial "
                "or it is not a default choice. Use chronos_3_small or timestral."
            )
        candidates = [requested]
    else:
        candidates = ["chronos_3_small", "timestral"]
    statuses = []
    for model_id in candidates:
        model = _provider(model_id)
        status = model.check_model()
        statuses.append((model_id, status))
        if status["status"] not in {"cached", "loaded"}:
            continue
        try:
            model.verify_cached_model()
        except DomainError as error:
            raise DemoError(
                f"the cached {status.get('label', model_id)} model could not be loaded "
                f"({error.code}). Run forecast-anything model prepare {model_id}, then the demo again."
            ) from None
        return model_id, model
    first = candidates[0]
    status = statuses[0][1]
    raise DemoError(
        f"{status.get('label', first)} is not ready (status: {status['status']}).\n"
        f"Prepare it once, then run the demo again:\n  forecast-anything model prepare {first}\n"
        f"Weights license: {status.get('weights_license', 'see the model licence')} "
        "(see forecast-anything model status)."
    )


def _all_origins(store: BacktestStore, backtest_id: str) -> tuple[OriginOutcome, ...]:
    origins: list[OriginOutcome] = []
    offset = 0
    while True:
        page = store.list_origins(backtest_id, offset=offset, limit=50)
        origins.extend(page.origins)
        if page.next_offset is None:
            return tuple(origins)
        offset = page.next_offset


def _final_forecast_origins(
    ledger: Ledger, store: BacktestStore, backtest_id: str
) -> tuple[BacktestForecastOrigin, ...]:
    """Every evaluated final-partition origin, paged the way the view reads them."""
    reader = scored_cells_reader(ledger, store.get_report(backtest_id))
    final = tuple(
        origin
        for origin in _all_origins(store, backtest_id)
        if origin.status == "evaluated" and origin.partition == "final"
    )
    pages: list[BacktestForecastOrigin] = []
    offset: int | None = 0
    while offset is not None:
        page, offset = forecast_origins(
            final, offset=offset, limit=10, cells_for=reader
        )
        pages.extend(page)
    return tuple(pages)


def _progress(done: int, total: int) -> None:
    if done % PROGRESS_EVERY == 0 or done == total:
        _say(f"  {done} of {total} origins")


def _fetch(target: DemoTarget) -> list[dict[str, Any]]:
    _say(f"fetching {target.label}...")
    try:
        rows = list(load_public_series(target.spec))
    except DomainError as error:
        reason = error.details.get("reason", error.code)
        raise DemoError(f"could not fetch {target.label}: {reason}.") from None
    if not rows:
        raise DemoError(f"the provider returned no daily values for {target.label}.")
    _say(f"  {len(rows)} daily values, {rows[0]['date']} to {rows[-1]['date']} (UTC)")
    return rows


@dataclass(frozen=True)
class DemoRun:
    """What one demo produces: the backtest, its final pages, and the next forecast."""

    presentation: BacktestPresentation
    final: tuple[BacktestForecastOrigin, ...]
    forecast: ForecastPresentation | None
    forecast_failure: str | None = None
    # The last published values the forecast saw, for the receipt's chart.
    recent: tuple[dict[str, Any], ...] = ()


RECENT_DAYS = 28


def _next_forecast(
    runtime: Runtime, plan: BacktestPlan, presentation: BacktestPresentation
) -> tuple[ForecastPresentation | None, str | None, tuple[dict[str, Any], ...]]:
    """Forecast from everything published at capture, over the backtest's own leads.

    Each backtest origin skipped the periods already under way when it was issued
    and scored the next ``horizon`` ones, so this forecast reaches just as far:
    skipped leads plus the horizon. The graph is the configured-run graph (model
    and weekly comparator), named so its presentation shows the comparator. A
    failure leaves the backtest receipt intact.
    """
    archive = plan.archive
    leads = presentation.summary.scored_lead_steps
    horizon = plan.selection.horizon + (max(leads) - 1 if leads else 0)
    try:
        snapshot = freeze(
            archive.observations,
            archive.captured_at,
            (f"source_revision={archive.source_revision}", *archive.assumptions),
        )
        graph = build_forecast_graph(
            archive.source_id,
            snapshot,
            plan.selection,
            plan.frequency,
            graph_id=f"configured-{plan.backtest_id}-next",
            horizon=horizon,
        )
        run = runtime.run(
            graph,
            {archive.source_id: snapshot},
            archive.captured_at,
            f"demo/next/{plan.backtest_id}",
        )
    except DomainError as error:
        return None, error.code, ()
    if run.state != "completed":
        return None, run.state, ()
    recent = tuple(
        {"timestamp": row.event_time.isoformat(), "value": row.value}
        for row in snapshot.observations[-RECENT_DAYS:]
    )
    return present_run(run), None, recent


def _backtest(
    target: DemoTarget, model: ForecastProvider, rows: list[dict[str, Any]]
) -> DemoRun:
    """Run the product's backtest on the fetched rows, then the next forecast."""
    spec = target.spec
    assumptions = source_assumptions(spec, rows)
    observations = _observations_from_rows(spec, rows)
    revision = SourceRevision(
        revision=source_revision(spec, assumptions), spec=spec, assumptions=assumptions
    )
    model_id = model.capabilities().provider_id
    providers: dict[str, ForecastProvider] = {
        model_id: model,
        BASELINE: SeasonalNaiveProvider(1),
    }
    selection = ForecastSelection(
        provider=model_id, horizon=HORIZON, options={}, baseline_period=BASELINE_PERIOD
    )
    plan = prepare_backtest(
        "demo",
        revision,
        observations,
        selection,
        BacktestSettings(max_origins_per_partition=MAX_ORIGINS),
        datetime.now(UTC),
        provider_contracts={
            name: providers[name].capabilities() for name in (model_id, BASELINE)
        },
    )
    with tempfile.TemporaryDirectory(prefix="forecast-anything-demo-") as scratch:
        ledger = Ledger(Path(scratch) / "demo.sqlite")
        runtime = Runtime(ledger, providers, {}, lambda: datetime.now(UTC))
        store = BacktestStore(ledger)
        _say(f"backtesting {len(plan.origins)} origins...")
        report = execute_backtest(
            runtime, store, plan, lease_guard=None, on_origin=_progress
        )
        origins = _all_origins(store, plan.backtest_id)
        reader = scored_cells_reader(ledger, report)
        cells = {
            origin.ordinal: reader(origin)
            for origin in origins
            if origin.status == "evaluated"
        }
        coverage = interval_coverage_by_partition(origins, cells)
        presentation = present_backtest(
            summarize_backtest_records(report, origins, interval_coverage=coverage)
        )
        final = _final_forecast_origins(ledger, store, plan.backtest_id)
        _say("forecasting the next days...")
        forecast, failure, recent = _next_forecast(runtime, plan, presentation)
    return DemoRun(presentation, final, forecast, failure, recent)


def _demo(target: DemoTarget, model: Any, *, open_browser: bool) -> int:
    started = time.monotonic()
    label = model.check_model().get("label", model.capabilities().provider_id)
    rows = _fetch(target)
    result = _backtest(target, model, rows)
    if result.forecast_failure is not None:
        _say(f"  the next forecast is not available ({result.forecast_failure})")
    folder, _ = downloads_folder()
    html = receipt_document(
        VIEW_PATH.read_text(encoding="utf-8"),
        static_payload(
            result.presentation, result.final, result.forecast, result.recent
        ),
    )
    name = write_exclusive(folder, target.stem, ".html", html.encode("utf-8"))
    path = folder / name
    print(
        terminal_receipt(
            f"Forecast Anything demo: {target.label}",
            result.presentation,
            forecast=result.forecast,
            data_line=f"{len(rows)} daily values, {rows[0]['date']} to {rows[-1]['date']} (UTC)",
            receipt_path=str(path),
            color=sys.stdout.isatty() and "NO_COLOR" not in os.environ,
            model_label=label,
        ),
        end="",
    )
    _say(f"done in {time.monotonic() - started:.0f} s")
    if open_browser:
        webbrowser.open(path.as_uri())
    return 0


def run_demo(args: Namespace) -> int:
    """Entry point for ``forecast-anything demo``; returns the process exit code."""
    try:
        target = demo_target(args.demo_source, args.target)
    except DemoError as error:
        print(f"forecast-anything demo: {error}", file=sys.stderr)
        return 2
    try:
        _, model = choose_model(getattr(args, "model", None))
        return _demo(target, model, open_browser=args.open)
    except DemoError as error:
        print(f"forecast-anything demo: {error}", file=sys.stderr)
        return 1
    except DomainError as error:
        print(f"forecast-anything demo: {error.code}", file=sys.stderr)
        return 1
    except OSError as error:
        print(
            f"forecast-anything demo: the receipt could not be written: {error}",
            file=sys.stderr,
        )
        return 1
