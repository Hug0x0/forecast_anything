"""Immutable storage for model comparison reports (migration 015)."""

from __future__ import annotations

from ..backtesting.contracts import canonical_json
from ..contracts import DomainError
from .contracts import ModelComparisonReport


class ComparisonStore:
    def __init__(self, ledger):
        self.ledger = ledger

    def put_report(self, report: ModelComparisonReport, *, lease_guard=None) -> None:
        report = ModelComparisonReport.model_validate(report.model_dump())
        content = canonical_json(report.model_dump(mode="json"))
        with self.ledger._transaction(lease_guard) as connection:
            row = connection.execute(
                "SELECT content FROM model_comparisons WHERE comparison_id = ?",
                (report.comparison_id,),
            ).fetchone()
            if row is not None:
                if row[0] != content:
                    raise DomainError(
                        "comparison_report_conflict",
                        {"comparison_id": report.comparison_id},
                    )
                return
            connection.execute(
                "INSERT INTO model_comparisons (comparison_id, source_id, content) VALUES (?, ?, ?)",
                (report.comparison_id, report.source_id, content),
            )

    def get_report(self, comparison_id: str) -> ModelComparisonReport:
        with self.ledger._connection() as connection:
            row = connection.execute(
                "SELECT content FROM model_comparisons WHERE comparison_id = ?",
                (comparison_id,),
            ).fetchone()
        if row is None:
            raise DomainError("not_found", {"comparison_id": comparison_id})
        return ModelComparisonReport.model_validate_json(row[0])
