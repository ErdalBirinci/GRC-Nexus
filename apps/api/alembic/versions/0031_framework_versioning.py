"""Add framework versions and cross-framework mapping approval.

Revision ID: 0031_framework_versioning
Revises: 0030_durable_jobs
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0031_framework_versioning"
down_revision: str | None = "0030_durable_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    (
        "framework.manage",
        "Manage framework versions and cross-framework mapping approvals.",
    ),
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
        "framework_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("framework_id", sa.Uuid(), nullable=False),
        sa.Column("version_label", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="draft", nullable=False),
        sa.Column("published_at", sa.Date(), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("source_reference", sa.String(length=255), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=True),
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
        sa.CheckConstraint("version_label <> ''", name="version_label_not_blank"),
        sa.CheckConstraint("status IN ('draft', 'active', 'retired')", name="status_valid"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from",
            name="effective_dates_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_framework_versions_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["framework_id"],
            ["frameworks.id"],
            name="fk_framework_versions_framework_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_framework_versions_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_framework_versions"),
        sa.UniqueConstraint(
            "tenant_id",
            "id",
            name="uq_framework_versions_tenant_id_id",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "framework_id",
            "version_label",
            name="uq_framework_versions_tenant_framework_label",
        ),
    )
    op.create_index(
        "ix_framework_versions_tenant_framework",
        "framework_versions",
        ["tenant_id", "framework_id"],
    )
    op.create_index(
        "ix_framework_versions_tenant_status",
        "framework_versions",
        ["tenant_id", "status"],
    )

    op.create_table(
        "cross_framework_mappings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("source_requirement_id", sa.Uuid(), nullable=False),
        sa.Column("target_requirement_id", sa.Uuid(), nullable=False),
        sa.Column("relationship", sa.String(length=20), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("created_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("reviewed_by_membership_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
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
            "relationship IN ('equivalent', 'partial', 'related')",
            name="relationship_valid",
        ),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status_valid"),
        sa.CheckConstraint(
            "source_requirement_id <> target_requirement_id", name="not_self_mapping"
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (reviewed_by_membership_id IS NULL) "
            "AND (status = 'pending') = (reviewed_at IS NULL)",
            name="review_pair_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_cross_framework_mappings_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_requirement_id"],
            ["requirements.id"],
            name="fk_cross_framework_mappings_source",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["target_requirement_id"],
            ["requirements.id"],
            name="fk_cross_framework_mappings_target",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_cross_framework_mappings_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reviewed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_cross_framework_mappings_tenant_reviewer",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cross_framework_mappings"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_cross_framework_mappings_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "source_requirement_id",
            "target_requirement_id",
            name="uq_cross_framework_mappings_pair",
        ),
    )
    op.create_index(
        "ix_cross_framework_mappings_tenant_status",
        "cross_framework_mappings",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_cross_framework_mappings_source",
        "cross_framework_mappings",
        ["tenant_id", "source_requirement_id"],
    )
    op.create_index(
        "ix_cross_framework_mappings_target",
        "cross_framework_mappings",
        ["tenant_id", "target_requirement_id"],
    )

    for table in ("framework_versions", "cross_framework_mappings"):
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

    op.execute(_DISABLE_GRANT_RLS)
    for code, _ in NEW_PERMISSIONS:
        op.execute(
            sa.text(
                """
                INSERT INTO role_permissions (role_id, permission_id, tenant_id)
                SELECT r.id, p.id, r.tenant_id
                FROM roles r
                CROSS JOIN permissions p
                WHERE r.name = 'Organization Administrator' AND p.code = :code
                ON CONFLICT DO NOTHING
                """
            ).bindparams(code=code)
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

    for table in ("cross_framework_mappings", "framework_versions"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    for index_name in (
        "ix_cross_framework_mappings_target",
        "ix_cross_framework_mappings_source",
        "ix_cross_framework_mappings_tenant_status",
    ):
        op.drop_index(index_name, table_name="cross_framework_mappings")
    op.drop_table("cross_framework_mappings")

    for index_name in (
        "ix_framework_versions_tenant_status",
        "ix_framework_versions_tenant_framework",
    ):
        op.drop_index(index_name, table_name="framework_versions")
    op.drop_table("framework_versions")
