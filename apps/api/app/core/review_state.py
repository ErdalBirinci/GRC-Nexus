"""Computed review due indicators shared by evidence and documents."""

from datetime import UTC, date, datetime, timedelta
from typing import Literal

ReviewState = Literal["not_set", "scheduled", "due_soon", "overdue", "not_applicable"]

DUE_SOON_DAYS = 30


def compute_review_state(
    due_on: date | None,
    status: str,
    *,
    inactive_statuses: frozenset[str],
    today: date | None = None,
) -> ReviewState:
    """Return a read-only review indicator derived from the due date and status."""

    if status in inactive_statuses:
        return "not_applicable"
    if due_on is None:
        return "not_set"
    reference = today or datetime.now(UTC).date()
    if due_on < reference:
        return "overdue"
    if due_on <= reference + timedelta(days=DUE_SOON_DAYS):
        return "due_soon"
    return "scheduled"
