"""Model comparison submission and reads for the job service.

These take the job service as a parameter, so the mixin keeps its own attributes.
"""

from __future__ import annotations

from hashlib import sha256
from typing import Any

from ..backtesting.contracts import canonical_json
from ..comparison.contracts import ModelComparisonRequest
from ..comparison.service import comparison_payload
from ..comparison.store import ComparisonStore
from ..contracts import DomainError


def _replay(service: Any, key: str, intent: dict):
    """The job already stored under this key, if its request is the same one.

    Readiness is not checked again: a retry returns the job it already made.
    """
    logical_key = f"api/{key}"
    job_id = sha256(logical_key.encode()).hexdigest()
    try:
        stored = service.queue.original_payload(job_id)
    except DomainError as error:
        if error.code != "not_found":
            raise
        return None
    if canonical_json(stored.get("request")) != canonical_json(intent):
        raise DomainError("idempotency_conflict", {"key": logical_key})
    return service.queue.get(job_id)


def submit_model_comparison(service: Any, request) -> Any:
    comparison = ModelComparisonRequest.model_validate(request.model_dump())
    intent = comparison.model_dump(mode="json")
    prior = _replay(service, request.key, intent)
    if prior is not None:
        return service.job(prior.job_id)
    payload = comparison_payload(service.runtime, service.catalog, comparison)
    try:
        job = service.queue.enqueue(f"api/{request.key}", payload)
    except DomainError as error:
        if error.code != "idempotency_conflict":
            raise
        # A concurrent request with the same body stored the job first.
        prior = _replay(service, request.key, intent)
        if prior is None:
            raise
        return service.job(prior.job_id)
    return service.job(job.job_id)


def read_comparison(service: Any, comparison_id: str):
    return ComparisonStore(service.runtime.ledger).get_report(comparison_id)
