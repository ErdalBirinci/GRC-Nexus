"""Scheduled report configuration and run history models."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base

REPORT_SCHEDULE_REPORT_TYPES = (
    "'dashboard', 'controls', 'risks', 'evidence', 'documents', "
    "'audits', 'audit_controls', 'findings', 'actions'"
)
REPORT_SCHEDULE_FORMATS = "'csv', 'pdf'"
REPORT_SCHEDULE_CADENCES = "'daily', 'weekly', 'monthly'"
REPORT_SCHEDULE_RUN_STATUSES = "'success', 'failed'"


class ReportSchedule(Base):
    __tablename__ = "report_schedules"
    __table_args__ = (
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint(
            f"report_type IN ({REPORT_SCHEDULE_REPORT_TYPES})", name="report_type_valid"
        ),
        CheckConstraint(f"format IN ({REPORT_SCHEDULE_FORMATS})", name="format_valid"),
        CheckConstraint(f"cadence IN ({REPORT_SCHEDULE_CADENCES})", name="cadence_valid"),
        CheckConstraint("hour_utc BETWEEN 0 AND 23", name="hour_utc_valid"),
        CheckConstraint("format <> 'pdf' OR report_type = 'dashboard'", name="pdf_dashboard_only"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_report_schedules_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_report_schedules_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "name", name="uq_report_schedules_tenant_name"),
        UniqueConstraint("tenant_id", "id", name="uq_report_schedules_tenant_id_id"),
        Index("ix_report_schedules_due", "tenant_id", "enabled", "next_run_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    report_type: Mapped[str] = mapped_column(String(32), nullable=False)
    format: Mapped[str] = mapped_column(String(8), nullable=False)
    cadence: Mapped[str] = mapped_column(String(16), nullable=False)
    hour_utc: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=6, server_default="6"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ReportScheduleRun(Base):
    __tablename__ = "report_schedule_runs"
    __table_args__ = (
        CheckConstraint(f"status IN ({REPORT_SCHEDULE_RUN_STATUSES})", name="status_valid"),
        CheckConstraint(f"format IN ({REPORT_SCHEDULE_FORMATS})", name="format_valid"),
        CheckConstraint("row_count >= 0", name="row_count_valid"),
        CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name="error_code_pair_valid"
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_report_schedule_runs_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "schedule_id"],
            ["report_schedules.tenant_id", "report_schedules.id"],
            ondelete="CASCADE",
            name="fk_report_schedule_runs_tenant_schedule",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_report_schedule_runs_tenant_id_id"),
        Index(
            "ix_report_schedule_runs_schedule_created",
            "tenant_id",
            "schedule_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    schedule_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    format: Mapped[str] = mapped_column(String(8), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
