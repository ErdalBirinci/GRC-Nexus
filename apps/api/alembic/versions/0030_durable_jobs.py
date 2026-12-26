"""Add durable job queue and scheduled integration/workflow fields.

Revision ID: 0030_durable_jobs
Revises: 0029_remediation_sla
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0030_durable_jobs"
down_revision: str | None = "0029_remediation_sla"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_queue",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=100), nullable=True),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "job_type IN ('integration_sync', 'automation_workflow')",
            name="job_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="status_valid",
        ),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_object"),
        sa.CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        sa.CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        sa.CheckConstraint("attempts <= max_attempts", name="attempts_within_max"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_job_queue_tenant_id",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_job_queue"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_job_queue_tenant_id_id"),
    )
    op.create_index(
        "ix_job_queue_tenant_status_available",
        "job_queue",
        ["tenant_id", "status", "available_at"],
    )
    op.create_index(
        "ix_job_queue_tenant_type_status",
        "job_queue",
        ["tenant_id", "job_type", "status"],
    )
    op.execute("ALTER TABLE job_queue ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE job_queue FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON job_queue
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )

    op.add_column("integrations", sa.Column("sync_interval_minutes", sa.Integer(), nullable=True))
    op.add_column(
        "integrations", sa.Column("next_sync_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        "sync_interval_valid",
        "integrations",
        "sync_interval_minutes IS NULL OR "
        "(sync_interval_minutes >= 5 AND sync_interval_minutes <= 10080)",
    )
    op.create_index(
        "ix_integrations_tenant_next_sync", "integrations", ["tenant_id", "next_sync_at"]
    )

    op.add_column(
        "automation_workflows",
        sa.Column("schedule_interval_minutes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "automation_workflows",
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_constraint("trigger_type_valid", "automation_workflows", type_="check")
    op.create_check_constraint(
        "trigger_type_valid",
        "automation_workflows",
        "trigger_type IN ('manual', 'integration_sync_completed', "
        "'integration_sync_failed', 'scheduled')",
    )
    op.create_check_constraint(
        "schedule_interval_valid",
        "automation_workflows",
        "schedule_interval_minutes IS NULL OR "
        "(schedule_interval_minutes >= 5 AND schedule_interval_minutes <= 10080)",
    )
    op.create_check_constraint(
        "scheduled_requires_interval",
        "automation_workflows",
        "trigger_type <> 'scheduled' OR schedule_interval_minutes IS NOT NULL",
    )
    op.create_index(
        "ix_automation_workflows_tenant_next_run",
        "automation_workflows",
        ["tenant_id", "next_run_at"],
    )

    op.drop_constraint("trigger_valid", "integration_sync_runs", type_="check")
    op.create_check_constraint(
        "trigger_valid",
        "integration_sync_runs",
        "trigger IN ('manual', 'scheduled')",
    )
    op.drop_constraint("trigger_valid", "automation_runs", type_="check")
    op.create_check_constraint(
        "trigger_valid",
        "automation_runs",
        "trigger IN ('manual', 'integration_sync', 'retry', 'scheduled')",
    )


def downgrade() -> None:
    op.execute("UPDATE automation_runs SET trigger = 'manual' WHERE trigger = 'scheduled'")
    op.execute("UPDATE integration_sync_runs SET trigger = 'manual' WHERE trigger = 'scheduled'")
    op.execute(
        "UPDATE automation_workflows SET trigger_type = 'manual', integration_id = NULL "
        "WHERE trigger_type = 'scheduled'"
    )

    op.drop_constraint("trigger_valid", "automation_runs", type_="check")
    op.create_check_constraint(
        "trigger_valid",
        "automation_runs",
        "trigger IN ('manual', 'integration_sync', 'retry')",
    )
    op.drop_constraint("trigger_valid", "integration_sync_runs", type_="check")
    op.create_check_constraint(
        "trigger_valid",
        "integration_sync_runs",
        "trigger IN ('manual')",
    )

    op.drop_index("ix_automation_workflows_tenant_next_run", table_name="automation_workflows")
    op.drop_constraint("scheduled_requires_interval", "automation_workflows", type_="check")
    op.drop_constraint("schedule_interval_valid", "automation_workflows", type_="check")
    op.drop_constraint("trigger_type_valid", "automation_workflows", type_="check")
    op.create_check_constraint(
        "trigger_type_valid",
        "automation_workflows",
        "trigger_type IN ('manual', 'integration_sync_completed', 'integration_sync_failed')",
    )
    op.drop_column("automation_workflows", "next_run_at")
    op.drop_column("automation_workflows", "schedule_interval_minutes")

    op.drop_index("ix_integrations_tenant_next_sync", table_name="integrations")
    op.drop_constraint("sync_interval_valid", "integrations", type_="check")
    op.drop_column("integrations", "next_sync_at")
    op.drop_column("integrations", "sync_interval_minutes")

    op.execute("DROP POLICY IF EXISTS tenant_isolation ON job_queue")
    op.drop_index("ix_job_queue_tenant_type_status", table_name="job_queue")
    op.drop_index("ix_job_queue_tenant_status_available", table_name="job_queue")
    op.drop_table("job_queue")
