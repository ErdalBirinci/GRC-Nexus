"""Add AI system and regulatory update registers and permissions.

Revision ID: 0032_governance_registers
Revises: 0031_framework_versioning
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0032_governance_registers"
down_revision: str | None = "0031_framework_versioning"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("governance.read", "View AI systems and regulatory updates."),
    ("governance.manage", "Create and update AI systems and regulatory updates."),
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
        "ai_systems",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("system_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=200), nullable=False),
        sa.Column(
            "lifecycle_status", sa.String(length=20), server_default="proposed", nullable=False
        ),
        sa.Column(
            "risk_classification", sa.String(length=20), server_default="minimal", nullable=False
        ),
        sa.Column(
            "screening_outcome",
            sa.String(length=20),
            server_default="not_required",
            nullable=False,
        ),
        sa.Column("human_oversight", sa.Text(), nullable=False),
        sa.Column("data_categories", sa.Text(), nullable=False),
        sa.Column("model_reference", sa.String(length=200), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
        sa.Column("next_review_at", sa.Date(), nullable=True),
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
        sa.CheckConstraint("system_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        sa.CheckConstraint("name <> ''", name="name_not_blank"),
        sa.CheckConstraint("purpose <> ''", name="purpose_not_blank"),
        sa.CheckConstraint("provider <> ''", name="provider_not_blank"),
        sa.CheckConstraint("human_oversight <> ''", name="oversight_not_blank"),
        sa.CheckConstraint("data_categories <> ''", name="data_categories_not_blank"),
        sa.CheckConstraint(
            "lifecycle_status IN ('proposed', 'development', 'production', 'retired')",
            name="lifecycle_status_valid",
        ),
        sa.CheckConstraint(
            "risk_classification IN ('minimal', 'limited', 'high', 'unacceptable')",
            name="risk_classification_valid",
        ),
        sa.CheckConstraint(
            "screening_outcome IN ('not_required', 'required', 'prohibited')",
            name="screening_outcome_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_ai_systems_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_ai_systems_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_ai_systems_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_systems"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_ai_systems_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "system_code", name="uq_ai_systems_tenant_code"),
    )
    op.create_index("ix_ai_systems_tenant_status", "ai_systems", ["tenant_id", "lifecycle_status"])
    op.create_index("ix_ai_systems_tenant_risk", "ai_systems", ["tenant_id", "risk_classification"])
    op.create_index(
        "ix_ai_systems_tenant_owner", "ai_systems", ["tenant_id", "owner_membership_id"]
    )

    op.create_table(
        "regulatory_updates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("reference_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("regulator", sa.String(length=200), nullable=False),
        sa.Column("jurisdiction", sa.String(length=120), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(length=500), nullable=True),
        sa.Column("published_at", sa.Date(), nullable=True),
        sa.Column("effective_at", sa.Date(), nullable=True),
        sa.Column("impact_level", sa.String(length=16), server_default="medium", nullable=False),
        sa.Column("status", sa.String(length=16), server_default="new", nullable=False),
        sa.Column("impact_assessment", sa.Text(), nullable=True),
        sa.Column("affected_framework_id", sa.Uuid(), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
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
            "reference_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"
        ),
        sa.CheckConstraint("title <> ''", name="title_not_blank"),
        sa.CheckConstraint("regulator <> ''", name="regulator_not_blank"),
        sa.CheckConstraint("jurisdiction <> ''", name="jurisdiction_not_blank"),
        sa.CheckConstraint("summary <> ''", name="summary_not_blank"),
        sa.CheckConstraint("impact_level IN ('low', 'medium', 'high')", name="impact_valid"),
        sa.CheckConstraint(
            "status IN ('new', 'assessing', 'implemented', 'dismissed')", name="status_valid"
        ),
        sa.CheckConstraint(
            "effective_at IS NULL OR published_at IS NULL OR effective_at >= published_at",
            name="dates_ordered",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_regulatory_updates_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["affected_framework_id"],
            ["frameworks.id"],
            name="fk_regulatory_updates_framework",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_regulatory_updates_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_regulatory_updates_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_regulatory_updates"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_regulatory_updates_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "reference_code", name="uq_regulatory_updates_tenant_code"
        ),
    )
    op.create_index(
        "ix_regulatory_updates_tenant_status", "regulatory_updates", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_regulatory_updates_tenant_impact", "regulatory_updates", ["tenant_id", "impact_level"]
    )
    op.create_index(
        "ix_regulatory_updates_tenant_owner",
        "regulatory_updates",
        ["tenant_id", "owner_membership_id"],
    )

    for table in ("ai_systems", "regulatory_updates"):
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
        "Organization Administrator": ("governance.read", "governance.manage"),
        "Auditor": ("governance.read",),
        "Member": ("governance.read",),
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

    for table in ("regulatory_updates", "ai_systems"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    for index_name in (
        "ix_regulatory_updates_tenant_owner",
        "ix_regulatory_updates_tenant_impact",
        "ix_regulatory_updates_tenant_status",
    ):
        op.drop_index(index_name, table_name="regulatory_updates")
    op.drop_table("regulatory_updates")

    for index_name in (
        "ix_ai_systems_tenant_owner",
        "ix_ai_systems_tenant_risk",
        "ix_ai_systems_tenant_status",
    ):
        op.drop_index(index_name, table_name="ai_systems")
    op.drop_table("ai_systems")
