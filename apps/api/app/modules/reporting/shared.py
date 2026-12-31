"""Shared constants and query helpers for reporting services."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

CONTROL_STATUSES = (
    "not_assessed",
    "planned",
    "in_progress",
    "implemented",
    "not_applicable",
    "needs_improvement",
)
RISK_STATUSES = (
    "identified",
    "assessing",
    "treatment_planned",
    "in_treatment",
    "accepted",
    "closed",
)
EVIDENCE_STATUSES = ("draft", "submitted", "reviewed", "rejected", "expired", "archived")
DOCUMENT_STATUSES = ("draft", "in_review", "approved", "rejected", "retired")
AUDIT_STATUSES = ("planned", "in_progress", "completed", "cancelled")
AUDIT_CONTROL_STATUSES = ("not_tested", "in_progress", "passed", "failed", "not_applicable")
FINDING_SEVERITIES = ("low", "medium", "high", "critical")
ACTION_STATUSES = ("open", "in_progress", "blocked", "pending_approval", "completed", "cancelled")

_TERMINAL_ACTION_STATUSES = ("completed", "cancelled")
_ACTIVE_RISK_TREATMENT_STATUSES = ("planned", "in_progress")
_HIGH_RESIDUAL_THRESHOLD = 15
_OVERDUE_ITEM_LIMIT = 25
_RECENT_ACTIVITY_LIMIT = 10


def _percent(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator * 100, 1)


async def _status_counts(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    model: Any,
    status_column: Any,
    statuses: tuple[str, ...],
) -> dict[str, int]:
    rows = await session.execute(
        select(status_column, func.count())
        .where(model.tenant_id == tenant_id)
        .group_by(status_column)
    )
    counts = {status: 0 for status in statuses}
    for value, count in rows.all():
        if value in counts and isinstance(count, (int, float)):
            counts[value] = int(count)
    return counts


async def _count(session: AsyncSession, statement: Any) -> int:
    value = await session.scalar(statement)
    if isinstance(value, (int, float)):
        return int(value)
    return 0
