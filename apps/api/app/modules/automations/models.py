"""Automation Engine persistence models (workflows, runs and run steps)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base

TRIGGER_TYPES = "'manual', 'integration_sync_completed', 'integration_sync_failed', 'scheduled'"
WORKFLOW_STATUSES = "'active', 'inactive'"
RUN_TRIGGERS = "'manual', 'integration_sync', 'retry', 'scheduled'"
RUN_STATUSES = "'running', 'completed', 'failed'"
STEP_STATUSES = "'succeeded', 'failed', 'skipped'"


class AutomationWorkflow(Base):
    __tablename__ = "automation_workflows"
    __table_args__ = (
        CheckConstraint("template_key ~ '^[a-z0-9][a-z0-9-]{1,63}$'", name="template_key_format"),
        CheckConstraint("name <> ''", name="name_not_blank"),
        CheckConstraint(f"trigger_type IN ({TRIGGER_TYPES})", name="trigger_type_valid"),
        CheckConstraint(f"status IN ({WORKFLOW_STATUSES})", name="status_valid"),
        CheckConstraint(
            "schedule_interval_minutes IS NULL OR "
            "(schedule_interval_minutes >= 5 AND schedule_interval_minutes <= 10080)",
            name="schedule_interval_valid",
        ),
        CheckConstraint(
            "trigger_type <> 'scheduled' OR schedule_interval_minutes IS NOT NULL",
            name="scheduled_requires_interval",
        ),
        CheckConstraint(
            "trigger_type <> 'manual' OR integration_id IS NULL",
            name="manual_trigger_has_no_integration",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_automation_workflows_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "integration_id"],
            ["integrations.tenant_id", "integrations.id"],
            ondelete="RESTRICT",
            name="fk_automation_workflows_tenant_integration",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "recipient_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_automation_workflows_tenant_recipient",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_automation_workflows_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_automation_workflows_tenant_id_id"),
        UniqueConstraint("tenant_id", "name", name="uq_automation_workflows_tenant_name"),
        Index("ix_automation_workflows_tenant_status", "tenant_id", "status"),
        Index("ix_automation_workflows_tenant_trigger", "tenant_id", "trigger_type"),
        Index("ix_automation_workflows_tenant_integration", "tenant_id", "integration_id"),
        Index("ix_automation_workflows_tenant_creator", "tenant_id", "created_by_membership_id"),
        Index("ix_automation_workflows_tenant_next_run", "tenant_id", "next_run_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    template_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False)
    integration_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    recipient_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    schedule_interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class AutomationRun(Base):
    __tablename__ = "automation_runs"
    __table_args__ = (
        CheckConstraint(f"trigger IN ({RUN_TRIGGERS})", name="trigger_valid"),
        CheckConstraint(f"status IN ({RUN_STATUSES})", name="status_valid"),
        CheckConstraint("attempt >= 1", name="attempt_positive"),
        CheckConstraint("steps_total >= 0", name="steps_total_non_negative"),
        CheckConstraint("steps_succeeded >= 0", name="steps_succeeded_non_negative"),
        CheckConstraint("steps_succeeded <= steps_total", name="steps_succeeded_within_total"),
        CheckConstraint("duration_ms >= 0", name="duration_non_negative"),
        CheckConstraint(
            "status <> 'failed' OR (error_message IS NOT NULL AND btrim(error_message) <> '')",
            name="failed_requires_message",
        ),
        CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)",
            name="finished_matches_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_automation_runs_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "workflow_id"],
            ["automation_workflows.tenant_id", "automation_workflows.id"],
            ondelete="RESTRICT",
            name="fk_automation_runs_tenant_workflow",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "retried_from_run_id"],
            ["automation_runs.tenant_id", "automation_runs.id"],
            ondelete="RESTRICT",
            name="fk_automation_runs_tenant_retried_from",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "triggered_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_automation_runs_tenant_triggerer",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_automation_runs_tenant_id_id"),
        UniqueConstraint(
            "tenant_id", "retried_from_run_id", name="uq_automation_runs_tenant_retried_from"
        ),
        Index(
            "ix_automation_runs_tenant_workflow_started", "tenant_id", "workflow_id", "started_at"
        ),
        Index("ix_automation_runs_tenant_status_started", "tenant_id", "status", "started_at"),
        Index("ix_automation_runs_tenant_triggerer", "tenant_id", "triggered_by_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    workflow_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    trigger: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    retried_from_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    trigger_payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    steps_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    steps_succeeded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    triggered_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)


class AutomationRunStep(Base):
    __tablename__ = "automation_run_steps"
    __table_args__ = (
        CheckConstraint("step_index >= 0", name="step_index_non_negative"),
        CheckConstraint("action ~ '^[a-z][a-z0-9_.-]{1,63}$'", name="action_format"),
        CheckConstraint(f"status IN ({STEP_STATUSES})", name="status_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_automation_run_steps_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            ["automation_runs.tenant_id", "automation_runs.id"],
            ondelete="CASCADE",
            name="fk_automation_run_steps_tenant_run",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_automation_run_steps_tenant_id_id"),
        UniqueConstraint("tenant_id", "run_id", "step_index", name="uq_automation_run_steps_index"),
        Index("ix_automation_run_steps_tenant_run", "tenant_id", "run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str | None] = mapped_column(String(300), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
