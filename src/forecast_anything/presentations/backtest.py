"""Stored backtest evidence and comparison projections."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from ..backtesting.contracts import BacktestReport, OriginOutcome, PartitionScore
from ..contracts import (
    Contract,
    ForecastSelection,
    Identifier,
    PartitionIntervalCoverage,
    WatchView,
)
from ..providers.base import frequency_step


class FinalOriginPoint(Contract):
    """Chart-ready per-origin scores, never forecast or source values."""

    ordinal: int
    target_start: AwareDatetime
    target_end: AwareDatetime
    status: Literal["evaluated", "excluded", "failed", "insufficient_evidence"]
    model_mae: float | None = None
    baseline_mae: float | None = None
    evaluation_id: Identifier | None = None
    reason_code: Identifier | None = None


class UnscoredOrigins(Contract):
    """How many origins of a partition were not scored, and why."""

    partition: Literal["exploration", "selection", "final"]
    status: Literal["excluded", "failed", "insufficient_evidence"]
    reason_code: Identifier | None
    count: int


class WatchBacktestSummary(Contract):
    migration_reason: Identifier | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    watch_id: Identifier
    lifecycle: Literal["candidate", "evaluating", "active", "paused", "unsupported"]
    quality: Literal["provisional", "usable", "stale", "degraded"]
    evidence_applicable: bool
    reevaluation_required: bool
    candidate_invalidated: bool
    operational: bool
    linked_to_backtest: bool
    decision_backtest_id: Identifier | None = None
    decision_action: Literal["activate", "provisional", "reject"] | None = None
    reason_codes: tuple[Identifier, ...] = ()
    final_evaluation_count: int | None = None


class BacktestSummary(Contract):
    backtest_id: Identifier
    report_id: Identifier
    source_id: Identifier
    source_revision: Identifier
    captured_at: AwareDatetime
    status: Literal["completed", "insufficient_evidence"]
    selection: ForecastSelection
    frequency: Identifier
    partitions: tuple[PartitionScore, ...]
    # Per partition: scored cells whose actual fell inside the model's 0.1-0.9
    # band (nominally 80%). Computed by the core from the stored runs.
    partition_interval_coverage: tuple[PartitionIntervalCoverage, ...]
    final_comparison: Literal[
        "model_lower_mae", "model_higher_mae", "equal_mae", "unavailable"
    ]
    # The headline answer on the final partition, worded as the receipt words it.
    verdict_text: str
    relative_mae: float | None
    relative_mae_reason: (
        Literal["no_matched_cells", "zero_baseline_mae", "ratio_unrepresentable"] | None
    )
    metric_definition: str
    interpretation_limit: str
    final_origin_points: Annotated[tuple[FinalOriginPoint, ...], Field(max_length=50)]
    assumptions: tuple[str, ...]
    watch: WatchBacktestSummary | None = None
    unscored_origins: tuple[UnscoredOrigins, ...] = ()
    # Steps from an evaluated origin to its first scored target: 1 is the next
    # period; more means the periods in between had started before issuance.
    scored_lead_steps: tuple[int, ...] = ()


class BacktestPresentation(Contract):
    schema_version: Literal["backtest-presentation-v1"] = "backtest-presentation-v1"
    visual_destination: Literal["comparison"] = "comparison"
    summary: BacktestSummary


def baseline_label(period: int) -> str:
    """Name the seasonal comparator for daily data, as the receipt view does."""
    if period == 1:
        return "previous-period baseline"
    if period == 7:
        return "weekly seasonal baseline"
    return f"seasonal baseline with period {period}"


def headline(status: str, final_comparison: str, baseline_period: int) -> str:
    """The one-line answer on the final partition; the receipt and summaries share it."""
    if status == "insufficient_evidence":
        return "Not enough evidence to compare yet"
    baseline = baseline_label(baseline_period)
    if final_comparison == "model_lower_mae":
        return f"Lower error than the {baseline}"
    if final_comparison == "model_higher_mae":
        return f"Higher error than the {baseline}"
    if final_comparison == "equal_mae":
        return f"Same error as the {baseline}"
    return "No comparison is available"


def summarize_backtest_records(
    report: BacktestReport,
    origins: tuple[OriginOutcome, ...],
    watch: WatchView | None = None,
    *,
    interval_coverage: tuple[PartitionIntervalCoverage, ...],
) -> BacktestSummary:
    """Project stored report/origin/watch facts without recomputing a score."""
    report = BacktestReport.model_validate(report.model_dump())
    origins = tuple(OriginOutcome.model_validate(item.model_dump()) for item in origins)
    if any(item.backtest_id != report.backtest_id for item in origins) or len(
        {item.ordinal for item in origins}
    ) != len(origins):
        raise ValueError("summary origin lineage mismatch")
    coverage = tuple(
        PartitionIntervalCoverage.model_validate(item.model_dump())
        for item in interval_coverage
    )
    if tuple(item.partition for item in coverage) != tuple(
        score.partition for score in report.partitions
    ):
        raise ValueError("summary interval coverage partition mismatch")
    for item, score in zip(coverage, report.partitions, strict=True):
        if item.interval_cells > score.matched_count:
            raise ValueError("interval coverage exceeds matched cells")

    final_score = next(
        score for score in report.partitions if score.partition == "final"
    )
    final_origins = tuple(
        sorted(
            (item for item in origins if item.partition == "final"),
            key=lambda item: item.ordinal,
        )
    )
    if len(final_origins) != final_score.planned:
        raise ValueError("summary final origin count mismatch")

    model_mae, baseline_mae = final_score.model_mae, final_score.baseline_mae
    if model_mae is None or baseline_mae is None:
        comparison = "unavailable"
    elif model_mae < baseline_mae:
        comparison = "model_lower_mae"
    elif model_mae > baseline_mae:
        comparison = "model_higher_mae"
    else:
        comparison = "equal_mae"

    watch_summary = None
    if watch is not None:
        watch = WatchView.model_validate(watch.model_dump())
        decision = watch.eligibility_decision
        linked = decision is not None and decision.backtest_id == report.backtest_id
        watch_summary = WatchBacktestSummary(
            watch_id=watch.watch_id,
            migration_reason=watch.migration_reason,
            lifecycle=watch.lifecycle,
            quality=watch.quality,
            evidence_applicable=watch.evidence_applicable,
            reevaluation_required=watch.reevaluation_required,
            candidate_invalidated=watch.candidate_invalidated,
            operational=watch.operational,
            linked_to_backtest=linked,
            decision_backtest_id=decision.backtest_id if decision else None,
            decision_action=decision.action if linked else None,
            reason_codes=decision.reason_codes if linked else (),
            final_evaluation_count=len(decision.evaluation_ids) if linked else None,
        )

    return BacktestSummary(
        backtest_id=report.backtest_id,
        report_id=report.report_id,
        source_id=report.source_id,
        source_revision=report.source_revision,
        captured_at=report.captured_at,
        status=report.status,
        selection=report.selection,
        frequency=report.frequency,
        partitions=report.partitions,
        partition_interval_coverage=coverage,
        final_comparison=comparison,
        verdict_text=headline(
            report.status, comparison, report.selection.baseline_period
        ),
        relative_mae=final_score.relative_mae,
        relative_mae_reason=final_score.relative_mae_reason,
        metric_definition=(
            "MAE is mean absolute error on matched evaluated cells; lower is better. "
            "relative_mae is model_mae / baseline_mae."
        ),
        interpretation_limit=(
            "These scores describe only the recorded matched cells; they do not "
            "establish future accuracy or statistical significance."
        ),
        final_origin_points=tuple(
            FinalOriginPoint(
                ordinal=item.ordinal,
                target_start=item.target_start,
                target_end=item.target_end,
                status=item.status,
                model_mae=item.model_mae,
                baseline_mae=item.baseline_mae,
                evaluation_id=item.evaluation_id,
                reason_code=item.reason_code,
            )
            for item in final_origins
        ),
        assumptions=report.assumptions,
        watch=watch_summary,
        unscored_origins=_unscored(origins),
        scored_lead_steps=_leads(report.frequency, origins),
    )


_PARTITION_ORDER = {"exploration": 0, "selection": 1, "final": 2}


def _leads(frequency: str, origins) -> tuple[int, ...]:
    step = frequency_step(frequency)
    return tuple(
        sorted(
            {
                (item.target_start - item.nominal_origin) // step
                for item in origins
                if item.status == "evaluated"
            }
        )
    )


def _unscored(origins) -> tuple[UnscoredOrigins, ...]:
    counts: dict[tuple, int] = {}
    for item in origins:
        if item.status != "evaluated":
            key = (item.partition, item.status, item.reason_code)
            counts[key] = counts.get(key, 0) + 1
    return tuple(
        UnscoredOrigins(partition=p, status=s, reason_code=r, count=n)
        for (p, s, r), n in sorted(
            counts.items(),
            key=lambda entry: (
                _PARTITION_ORDER[entry[0][0]],
                entry[0][1],
                entry[0][2] or "",
            ),
        )
    )


def present_backtest(summary: BacktestSummary) -> BacktestPresentation:
    return BacktestPresentation(summary=summary)
