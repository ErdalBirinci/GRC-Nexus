"""Durable aggregate operational metrics shared by all API processes."""

from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, String, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base

INVITATION_EMAIL_METRIC_KEYS = (
    "send_total",
    "sent_total",
    "resend_total",
    "cancelled_total",
    "failed_total",
    "retry_total",
    "bounced_total",
)
OPERATION_METRIC_KEYS = (
    "integration_sync_failures_total",
    "automation_run_failures_total",
    "job_failures_total",
    "audit_shipper_failures_total",
    "remediation_escalations_total",
)


def _metric_name(key: str) -> str:
    if key in INVITATION_EMAIL_METRIC_KEYS:
        return f"invitation_email.{key}"
    if key in OPERATION_METRIC_KEYS:
        return f"operations.{key}"
    raise ValueError(f"Unknown metric: {key}")


def empty_metrics_snapshot() -> dict[str, dict[str, int]]:
    return {
        "invitation_email": dict.fromkeys(INVITATION_EMAIL_METRIC_KEYS, 0),
        "operations": dict.fromkeys(OPERATION_METRIC_KEYS, 0),
    }


class ApplicationMetric(Base):
    __tablename__ = "application_metrics"
    __table_args__ = (CheckConstraint("value >= 0", name="value_valid"),)

    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


async def increment_metrics(session: AsyncSession, increments: Mapping[str, int]) -> None:
    """Add counters inside the caller's transaction so rollbacks discard the change."""
    rows: list[dict[str, object]] = []
    for key, amount in increments.items():
        name = _metric_name(key)
        if amount < 0:
            raise ValueError("Metric increments must not be negative.")
        if amount > 0:
            rows.append({"name": name, "value": amount})
    if not rows:
        return
    statement = pg_insert(ApplicationMetric).values(rows)
    statement = statement.on_conflict_do_update(
        index_elements=[ApplicationMetric.name],
        set_={
            "value": ApplicationMetric.value + statement.excluded.value,
            "updated_at": func.now(),
        },
    )
    await session.execute(statement)


async def read_metrics(session: AsyncSession) -> dict[str, dict[str, int]]:
    names = {
        _metric_name(key): (group, key)
        for group, keys in (
            ("invitation_email", INVITATION_EMAIL_METRIC_KEYS),
            ("operations", OPERATION_METRIC_KEYS),
        )
        for key in keys
    }
    rows = (
        await session.execute(
            select(ApplicationMetric.name, ApplicationMetric.value).where(
                ApplicationMetric.name.in_(names)
            )
        )
    ).all()
    snapshot = empty_metrics_snapshot()
    for name, value in rows:
        group, key = names[name]
        snapshot[group][key] = int(value)
    return snapshot
