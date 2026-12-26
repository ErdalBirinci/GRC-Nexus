"""Add Integration Hub tables and permissions.

Revision ID: 0024_integration_hub
Revises: 0023_upload_quarantine
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0024_integration_hub"
down_revision: str | None = "0023_upload_quarantine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("integration.read", "View the connector catalog and tenant integrations."),
    ("integration.manage", "Create, configure, test and synchronize integrations."),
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
        "integrations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("connector_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("credentials_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("credentials_nonce", sa.LargeBinary(), nullable=True),
        sa.Column(
            "credentials_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("last_test_status", sa.String(length=16), server_default="never", nullable=False),
        sa.Column("last_test_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_message", sa.String(length=300), nullable=True),
        sa.Column("last_sync_status", sa.String(length=16), server_default="never", nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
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
            "connector_key ~ '^[a-z0-9][a-z0-9-]{1,63}$'", name="connector_key_format"
        ),
        sa.CheckConstraint("name <> ''", name="name_not_blank"),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="status_valid"),
        sa.CheckConstraint(
            "last_test_status IN ('never', 'passed', 'failed', 'simulated')",
            name="last_test_status_valid",
        ),
        sa.CheckConstraint(
            "last_sync_status IN ('never', 'completed', 'failed')",
            name="last_sync_status_valid",
        ),
        sa.CheckConstraint("jsonb_typeof(config) = 'object'", name="config_object"),
        sa.CheckConstraint(
            "jsonb_typeof(credentials_fields) = 'array'", name="credentials_fields_array"
        ),
        sa.CheckConstraint(
            "(credentials_ciphertext IS NULL) = (credentials_nonce IS NULL)",
            name="credentials_pair_valid",
        ),
        sa.CheckConstraint(
            "(credentials_ciphertext IS NULL) = (jsonb_array_length(credentials_fields) = 0)",
            name="credentials_fields_match",
        ),
        sa.CheckConstraint(
            "(last_test_at IS NULL) = (last_test_status = 'never')",
            name="last_test_pair_valid",
        ),
        sa.CheckConstraint(
            "(last_sync_at IS NULL) = (last_sync_status = 'never')",
            name="last_sync_pair_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_integrations_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_integrations_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_integrations"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_integrations_tenant_name"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_integrations_tenant_id_id"),
    )
    op.create_index("ix_integrations_tenant_status", "integrations", ["tenant_id", "status"])
    op.create_index(
        "ix_integrations_tenant_connector", "integrations", ["tenant_id", "connector_key"]
    )
    op.create_index(
        "ix_integrations_tenant_creator", "integrations", ["tenant_id", "created_by_membership_id"]
    )

    op.create_table(
        "integration_sync_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("integration_id", sa.Uuid(), nullable=False),
        sa.Column("trigger", sa.String(length=16), server_default="manual", nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("records_fetched", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duration_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column(
            "summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("triggered_by_membership_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("trigger IN ('manual')", name="trigger_valid"),
        sa.CheckConstraint("mode IN ('live', 'simulated')", name="mode_valid"),
        sa.CheckConstraint("status IN ('completed', 'failed')", name="status_valid"),
        sa.CheckConstraint("records_fetched >= 0", name="records_fetched_non_negative"),
        sa.CheckConstraint("duration_ms >= 0", name="duration_ms_non_negative"),
        sa.CheckConstraint("jsonb_typeof(summary) = 'object'", name="summary_object"),
        sa.CheckConstraint("finished_at >= started_at", name="finished_after_started"),
        sa.CheckConstraint(
            "(status = 'failed') = (error_message IS NOT NULL)", name="error_message_pair_valid"
        ),
        sa.CheckConstraint(
            "(mode = 'simulated') = (summary ? 'simulated')", name="simulated_summary_marker"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_integration_sync_runs_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "integration_id"],
            ["integrations.tenant_id", "integrations.id"],
            name="fk_integration_sync_runs_tenant_integration",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "triggered_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_integration_sync_runs_tenant_triggerer",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_integration_sync_runs"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_integration_sync_runs_tenant_id_id"),
    )
    op.create_index(
        "ix_integration_sync_runs_tenant_integration_started",
        "integration_sync_runs",
        ["tenant_id", "integration_id", "started_at"],
    )
    op.create_index(
        "ix_integration_sync_runs_tenant_triggerer",
        "integration_sync_runs",
        ["tenant_id", "triggered_by_membership_id"],
    )

    for table in ("integrations", "integration_sync_runs"):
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
        "Organization Administrator": ("integration.read", "integration.manage"),
        "Auditor": ("integration.read",),
        "Member": ("integration.read",),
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

    for table in ("integration_sync_runs", "integrations"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    op.drop_index("ix_integration_sync_runs_tenant_triggerer", table_name="integration_sync_runs")
    op.drop_index(
        "ix_integration_sync_runs_tenant_integration_started",
        table_name="integration_sync_runs",
    )
    op.drop_table("integration_sync_runs")
    op.drop_index("ix_integrations_tenant_creator", table_name="integrations")
    op.drop_index("ix_integrations_tenant_connector", table_name="integrations")
    op.drop_index("ix_integrations_tenant_status", table_name="integrations")
    op.drop_table("integrations")
