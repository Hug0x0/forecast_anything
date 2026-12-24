"""Strict readers for the fields of a public provider's payload."""

from __future__ import annotations

from datetime import date
from typing import Any

from ..contracts import DomainError


def invalid_data() -> DomainError:
    return DomainError("invalid_source_data", {"reason": "unexpected_public_payload"})


def count(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise invalid_data()
    return value


def day(value: Any) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise invalid_data() from None
