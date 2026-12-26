"""Add Automation Engine tables and permissions.

Revision ID: 0026_automation_engine
Revises: 0025_privacy_operations
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0026_automation_engine"
down_revision: str | None = "0025_privacy_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("automation.read", "View workflow templates, workflows, runs and run steps."),
    ("automation.manage", "Create workflows, run workflows manually and retry failed runs."),
)

_DISABLE_GRANT_RLS = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'roles' AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.roles NO FORCE ROW LEVEL SECURITY;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'role_permissions'
          AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.role_permissions NO FORCE ROW LEVEL SECURITY;
    END IF;
END
$$;
"""

_ENABLE_GRANT_RLS = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'roles' AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.roles FORCE ROW LEVEL SECURITY;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_roles r ON r.oid = c.relowner
        WHERE n.nspname = 'public' AND c.relname = 'role_permissions'
          AND r.rolname = current_user
    ) THEN
        ALTER TABLE public.role_permissions FORCE ROW LEVEL SECURITY;
    END IF;
END
$$;
"""


def upgrade() -> None:
    op.create_table(
        "automation_workflows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("template_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("trigger_type", sa.String(length=32), nullable=False),
        sa.Column("integration_id", sa.Uuid(), nullable=True),
        sa.Column("recipient_membership_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("created_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "template_key ~ '^[a-z0-9][a-z0-9-]{1,63}$'", name="template_key_format"
        ),
        sa.CheckConstraint("name <> ''", name="name_not_blank"),
        sa.CheckConstraint(
            "trigger_type IN ('manual', 'integration_sync_completed', 'integration_sync_failed')",
            name="trigger_type_valid",
        ),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="status_valid"),
        sa.CheckConstraint(
            "trigger_type <> 'manual' OR integration_id IS NULL",
            name="manual_trigger_has_no_integration",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_automation_workflows_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "integration_id"],
            ["integrations.tenant_id", "integrations.id"],
            name="fk_automation_workflows_tenant_integration",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "recipient_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_automation_workflows_tenant_recipient",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_automation_workflows_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_automation_workflows"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_automation_workflows_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_automation_workflows_tenant_name"),
    )
    op.create_index(
        "ix_automation_workflows_tenant_status", "automation_workflows", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_automation_workflows_tenant_trigger",
        "automation_workflows",
        ["tenant_id", "trigger_type"],
    )
    op.create_index(
        "ix_automation_workflows_tenant_integration",
        "automation_workflows",
        ["tenant_id", "integration_id"],
    )
    op.create_index(
        "ix_automation_workflows_tenant_creator",
        "automation_workflows",
        ["tenant_id", "created_by_membership_id"],
    )

    op.create_table(
        "automation_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("trigger", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("retried_from_run_id", sa.Uuid(), nullable=True),
        sa.Column(
            "trigger_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("steps_total", sa.Integer(), nullable=False),
        sa.Column("steps_succeeded", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("triggered_by_membership_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "trigger IN ('manual', 'integration_sync', 'retry')", name="trigger_valid"
        ),
        sa.CheckConstraint("status IN ('running', 'completed', 'failed')", name="status_valid"),
        sa.CheckConstraint("attempt >= 1", name="attempt_positive"),
        sa.CheckConstraint("steps_total >= 0", name="steps_total_non_negative"),
        sa.CheckConstraint("steps_succeeded >= 0", name="steps_succeeded_non_negative"),
        sa.CheckConstraint("steps_succeeded <= steps_total", name="steps_succeeded_within_total"),
        sa.CheckConstraint("duration_ms >= 0", name="duration_non_negative"),
        sa.CheckConstraint(
            "status <> 'failed' OR (error_message IS NOT NULL AND btrim(error_message) <> '')",
            name="failed_requires_message",
        ),
        sa.CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)", name="finished_matches_status"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_automation_runs_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "workflow_id"],
            ["automation_workflows.tenant_id", "automation_workflows.id"],
            name="fk_automation_runs_tenant_workflow",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "retried_from_run_id"],
            ["automation_runs.tenant_id", "automation_runs.id"],
            name="fk_automation_runs_tenant_retried_from",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "triggered_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_automation_runs_tenant_triggerer",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_automation_runs"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_automation_runs_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "retried_from_run_id",
            name="uq_automation_runs_tenant_retried_from",
        ),
    )
    op.create_index(
        "ix_automation_runs_tenant_workflow_started",
        "automation_runs",
        ["tenant_id", "workflow_id", "started_at"],
    )
    op.create_index(
        "ix_automation_runs_tenant_status_started",
        "automation_runs",
        ["tenant_id", "status", "started_at"],
    )
    op.create_index(
        "ix_automation_runs_tenant_triggerer",
        "automation_runs",
        ["tenant_id", "triggered_by_membership_id"],
    )

    op.create_table(
        "automation_run_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("message", sa.String(length=300), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("step_index >= 0", name="step_index_non_negative"),
        sa.CheckConstraint("action ~ '^[a-z][a-z0-9_.-]{1,63}$'", name="action_format"),
        sa.CheckConstraint("status IN ('succeeded', 'failed', 'skipped')", name="status_valid"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_automation_run_steps_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            ["automation_runs.tenant_id", "automation_runs.id"],
            name="fk_automation_run_steps_tenant_run",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_automation_run_steps"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_automation_run_steps_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "run_id", "step_index", name="uq_automation_run_steps_index"
        ),
    )
    op.create_index(
        "ix_automation_run_steps_tenant_run", "automation_run_steps", ["tenant_id", "run_id"]
    )

    for table in ("automation_workflows", "automation_runs", "automation_run_steps"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    permissions = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("description", sa.String()),
    )
    op.bulk_insert(
        permissions,
        [
            {
                "id": uuid.uuid5(uuid.NAMESPACE_URL, f"grc-nexus:permission:{code}"),
                "code": code,
                "description": description,
            }
            for code, description in NEW_PERMISSIONS
        ],
    )

    grants = {
        "Organization Administrator": ("automation.read", "automation.manage"),
        "Auditor": ("automation.read",),
        "Member": ("automation.read",),
    }
    op.execute(_DISABLE_GRANT_RLS)
    for role_name, codes in grants.items():
        for code in codes:
            op.execute(
                sa.text(
                    """
                    INSERT INTO role_permissions (role_id, permission_id, tenant_id)
                    SELECT r.id, p.id, r.tenant_id
                    FROM roles r
                    CROSS JOIN permissions p
                    WHERE r.name = :role_name AND p.code = :code
                    ON CONFLICT DO NOTHING
                    """
                ).bindparams(role_name=role_name, code=code)
            )
    op.execute(_ENABLE_GRANT_RLS)


def downgrade() -> None:
    codes = [code for code, _ in NEW_PERMISSIONS]
    connection = op.get_bind()
    connection.execute(sa.text(_DISABLE_GRANT_RLS))
    connection.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE code IN :codes)"
        ).bindparams(sa.bindparam("codes", expanding=True)),
        {"codes": codes},
    )
    connection.execute(sa.text(_ENABLE_GRANT_RLS))
    connection.execute(
        sa.text("DELETE FROM permissions WHERE code IN :codes").bindparams(
            sa.bindparam("codes", expanding=True)
        ),
        {"codes": codes},
    )

    for table in ("automation_run_steps", "automation_runs", "automation_workflows"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    op.drop_index("ix_automation_run_steps_tenant_run", table_name="automation_run_steps")
    op.drop_table("automation_run_steps")

    for index_name in (
        "ix_automation_runs_tenant_triggerer",
        "ix_automation_runs_tenant_status_started",
        "ix_automation_runs_tenant_workflow_started",
    ):
        op.drop_index(index_name, table_name="automation_runs")
    op.drop_table("automation_runs")

    for index_name in (
        "ix_automation_workflows_tenant_creator",
        "ix_automation_workflows_tenant_integration",
        "ix_automation_workflows_tenant_trigger",
        "ix_automation_workflows_tenant_status",
    ):
        op.drop_index(index_name, table_name="automation_workflows")
    op.drop_table("automation_workflows")
