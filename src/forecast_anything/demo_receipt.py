"""Text and HTML renderings of one demo backtest: two shapes of the same receipt.

Pure functions over the core's presentation. The terminal text and the shareable
HTML both read the same summary, so they cannot disagree, and nothing here
recomputes a score.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from .contracts import BacktestForecastOrigin, PartitionIntervalCoverage
from .presentations.backtest import BacktestPresentation, BacktestSummary
from .presentations.forecast import ForecastPresentation, ForecastPresentationPoint

STATIC_SCHEMA = "forecast-anything-static-receipt-v1"
# Printed on every receipt, so a shared screenshot says where it came from.
REPO_URL = "https://github.com/francescogabrieli/forecast_anything"
# The built receipt view (apps/console, MCP app build) that the HTML file embeds.
VIEW_PATH = Path(__file__).resolve().parent / "mcp_adapter" / "ui_dist" / "context.html"
EMBED_ID = "fa-static-receipt"
_REASONS = {
    "no_interval_quantiles": "no 10-90% band",
    "no_evaluated_origins": "no evaluated origins",
}


def baseline_label(period: int) -> str:
    """Name the seasonal comparator for daily data, as the receipt view does."""
    if period == 1:
        return "previous-period baseline"
    if period == 7:
        return "weekly seasonal baseline"
    return f"seasonal baseline with period {period}"


def verdict(summary: BacktestSummary) -> str:
    """The headline answer on the final partition, worded as the view words it."""
    if summary.status == "insufficient_evidence":
        return "Not enough evidence to compare yet"
    baseline = baseline_label(summary.selection.baseline_period)
    if summary.final_comparison == "model_lower_mae":
        return f"Lower error than the {baseline}"
    if summary.final_comparison == "model_higher_mae":
        return f"Higher error than the {baseline}"
    if summary.final_comparison == "equal_mae":
        return f"Same error as the {baseline}"
    return "No comparison is available"


def _ratio(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def _band(item: PartitionIntervalCoverage) -> str:
    if item.interval_coverage is None or item.interval_cells == 0:
        reason = _REASONS.get(item.interval_coverage_reason or "", "not evaluable")
        return f"n/a ({reason})"
    return (
        f"{item.interval_coverage:.1%} ({item.covered_cells} of {item.interval_cells})"
    )


def count(value: float | None) -> str:
    """Three significant figures with a magnitude suffix, as the receipt view shows."""
    if value is None:
        return "-"
    magnitude = abs(value)
    scale, suffix = next(
        (step for step in ((1e9, "B"), (1e6, "M"), (1e3, "K")) if magnitude >= step[0]),
        (1.0, ""),
    )
    sign = "-" if value < 0 else ""
    return f"{sign}{float(f'{magnitude / scale:.3g}'):g}{suffix}"


def upcoming(forecast: ForecastPresentation) -> list[ForecastPresentationPoint]:
    """The model's periods that had not started at issue, in time order."""
    return sorted(
        (
            point
            for point in forecast.points
            if point.node_id == forecast.primary_node_id
            and not point.started_before_issue
        ),
        key=lambda point: point.timestamp,
    )


def _median(point: ForecastPresentationPoint) -> float | None:
    return point.point if point.point is not None else point.quantiles.get("0.5")


def _next_lines(forecast: ForecastPresentation | None) -> list[str]:
    if forecast is None:
        return ["Next days  not available; the backtest below still applies.", ""]
    points = upcoming(forecast)
    if not points:
        return ["Next days  no period after the issue time was forecast.", ""]
    rows = [
        (
            point.timestamp.strftime("%a %Y-%m-%d"),
            count(_median(point)),
            f"{count(point.quantiles.get('0.1'))} to {count(point.quantiles.get('0.9'))}"
            if "0.1" in point.quantiles and "0.9" in point.quantiles
            else "-",
        )
        for point in points
    ]
    head = ("Day (UTC)", "Median", "10-90% band")
    widths = [max(len(head[i]), *(len(row[i]) for row in rows)) for i in range(3)]
    unit = points[0].unit
    return [
        f"Next {len(points)} days, {unit}, issued {forecast.as_of:%Y-%m-%d %H:%M} UTC",
        *(
            "  ".join(text.ljust(widths[i]) for i, text in enumerate(row)).rstrip()
            for row in (head, *rows)
        ),
        "Days already under way at issue are forecast but left out here. The",
        "backtest below shows how often this model's band held on past days.",
        "",
    ]


def _table(summary: BacktestSummary) -> list[str]:
    coverage = {item.partition: item for item in summary.partition_interval_coverage}
    not_scored = [
        score.excluded + score.failed + score.insufficient
        for score in summary.partitions
    ]
    rows: list[tuple[str, str, str, str, str, str]] = [
        (
            score.partition,
            str(score.planned),
            str(score.evaluated),
            str(unscored),
            _ratio(score.relative_mae),
            _band(coverage[score.partition]),
        )
        for score, unscored in zip(summary.partitions, not_scored, strict=True)
    ]
    cells = sum(item.interval_cells for item in coverage.values())
    covered = sum(item.covered_cells for item in coverage.values())
    overall = f"{covered / cells:.1%} ({covered} of {cells})" if cells else "n/a"
    rows.append(
        (
            "overall",
            str(sum(score.planned for score in summary.partitions)),
            str(sum(score.evaluated for score in summary.partitions)),
            str(sum(not_scored)),
            "-",
            overall,
        )
    )
    head = (
        "Partition",
        "Planned",
        "Evaluated",
        "Not scored",
        "Relative MAE",
        "10-90% band",
    )
    widths = [max(len(head[i]), *(len(row[i]) for row in rows)) for i in range(6)]
    lines = ["  ".join(text.ljust(widths[i]) for i, text in enumerate(head)).rstrip()]
    lines += [
        "  ".join(text.ljust(widths[i]) for i, text in enumerate(row)).rstrip()
        for row in rows
    ]
    return lines


def terminal_receipt(
    title: str,
    presentation: BacktestPresentation,
    *,
    forecast: ForecastPresentation | None = None,
    data_line: str,
    receipt_path: str | None,
    color: bool = False,
    model_label: str = "Timestral 28M",
) -> str:
    """A compact ASCII receipt; bold only when the caller says stdout is a terminal."""
    summary = presentation.summary
    final = next(item for item in summary.partitions if item.partition == "final")
    headline = verdict(summary)
    if color:
        headline = f"\033[1m{headline}\033[0m"
    lines = [
        title,
        "=" * len(title),
        "",
        f"Verdict   {headline}",
        f"          Final partition, relative MAE {_ratio(final.relative_mae)} "
        "(model error / baseline error; below 1 favours the model)",
        f"Model     {model_label}, pinned checkpoint, CPU",
        f"Baseline  seasonal naive, period {summary.selection.baseline_period} "
        f"({baseline_label(summary.selection.baseline_period)})",
        f"Data      {data_line}",
        "",
        *_next_lines(forecast),
        "Backtest on past days",
        *_table(summary),
        "",
        "Coverage is the share of scored periods whose actual fell inside the model's",
        "10-90% band; the nominal share is 80%.",
        summary.interpretation_limit,
    ]
    lines += ["", f"Made with Forecast Anything: {REPO_URL}"]
    if receipt_path is not None:
        lines += [f"Receipt file: {receipt_path}"]
    return "\n".join(lines) + "\n"


def static_payload(
    presentation: BacktestPresentation,
    final_origins: Sequence[BacktestForecastOrigin],
    forecast: ForecastPresentation | None = None,
    recent: Sequence[dict] = (),
) -> dict:
    """The JSON the receipt view reads in static mode: presentation, final pages and,
    when it was issued, the next forecast with the published values it saw last."""
    payload = {
        "schema_version": STATIC_SCHEMA,
        "kind": "report",
        "presentation": presentation.model_dump(mode="json"),
        "final_origins": [origin.model_dump(mode="json") for origin in final_origins],
    }
    if forecast is not None:
        payload["forecast"] = forecast.model_dump(mode="json")
        payload["recent_actuals"] = list(recent)
    return payload


def receipt_document(view_html: str, payload: dict) -> str:
    """Embed the payload in the built view as inert JSON, so it stays one file."""
    data = json.dumps(
        payload, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    )
    # JSON never needs these characters raw here; escaping them keeps "</script>" out.
    safe = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    tag = f'<script type="application/json" id="{EMBED_ID}">{safe}</script>'
    index = view_html.rfind("</body>")
    if index == -1:
        raise ValueError("the receipt view has no body element")
    return view_html[:index] + tag + view_html[index:]
