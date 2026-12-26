"""Add vendor risk register, AI drafts and their permissions.

Revision ID: 0022_vendors_ai
Revises: 0017_reporting
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0022_vendors_ai"
down_revision: str | None = "0021_report_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("vendor.read", "View the vendor risk register and assessments."),
    ("vendor.manage", "Create and update vendors and vendor assessments."),
    ("ai.use", "Request cited AI drafting assistance."),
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
        "vendors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=24), server_default="other", nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("criticality", sa.String(length=20), server_default="medium", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("contact_name", sa.String(length=200), nullable=True),
        sa.Column("contact_email", sa.String(length=320), nullable=True),
        sa.Column("contact_phone", sa.String(length=60), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
        sa.Column("next_review_at", sa.Date(), nullable=True),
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
        sa.CheckConstraint("vendor_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        sa.CheckConstraint("name <> ''", name="name_not_blank"),
        sa.CheckConstraint(
            "category IN ('software', 'cloud', 'services', 'infrastructure', 'other')",
            name="category_valid",
        ),
        sa.CheckConstraint(
            "criticality IN ('low', 'medium', 'high', 'critical')",
            name="criticality_valid",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'inactive', 'under_review', 'terminated')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "contact_email IS NULL OR "
            "contact_email ~ '^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$'",
            name="contact_email_format",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["organizations.id"], name="fk_vendors_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_vendors_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vendors"),
        sa.UniqueConstraint("tenant_id", "vendor_code", name="uq_vendors_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_vendors_tenant_id_id"),
    )
    op.create_index("ix_vendors_tenant_status", "vendors", ["tenant_id", "status"])
    op.create_index("ix_vendors_tenant_criticality", "vendors", ["tenant_id", "criticality"])
    op.create_index("ix_vendors_tenant_owner", "vendors", ["tenant_id", "owner_membership_id"])

    op.create_table(
        "vendor_assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_date", sa.Date(), nullable=False),
        sa.Column("risk_rating", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="completed", nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("assessed_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("next_review_at", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "risk_rating IN ('low', 'medium', 'high', 'critical')", name="risk_rating_valid"
        ),
        sa.CheckConstraint(
            "status IN ('planned', 'in_progress', 'completed')", name="status_valid"
        ),
        sa.CheckConstraint("summary <> ''", name="summary_not_blank"),
        sa.CheckConstraint(
            "next_review_at IS NULL OR next_review_at >= assessment_date",
            name="next_review_after_assessment",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_vendor_assessments_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_vendor_assessments_tenant_vendor",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assessed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_vendor_assessments_tenant_assessor",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vendor_assessments"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_vendor_assessments_tenant_id_id"),
    )
    op.create_index(
        "ix_vendor_assessments_tenant_vendor", "vendor_assessments", ["tenant_id", "vendor_id"]
    )
    op.create_index("ix_vendor_assessments_vendor_id", "vendor_assessments", ["vendor_id"])

    op.create_table(
        "ai_drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("user_membership_id", sa.Uuid(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("draft_text", sa.Text(), nullable=False),
        sa.Column(
            "citations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(prompt) <> ''", name="prompt_not_blank"),
        sa.CheckConstraint("btrim(draft_text) <> ''", name="draft_text_not_blank"),
        sa.CheckConstraint("btrim(provider) <> ''", name="provider_not_blank"),
        sa.CheckConstraint("model IS NULL OR btrim(model) <> ''", name="model_not_blank"),
        sa.CheckConstraint("jsonb_typeof(citations) = 'array'", name="citations_array"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["organizations.id"], name="fk_ai_drafts_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_ai_drafts_tenant_user_membership",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_drafts"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_ai_drafts_tenant_id_id"),
    )
    op.create_index("ix_ai_drafts_tenant_created_at", "ai_drafts", ["tenant_id", "created_at"])
    op.create_index("ix_ai_drafts_tenant_user", "ai_drafts", ["tenant_id", "user_membership_id"])

    tenant_tables = ("vendors", "vendor_assessments", "ai_drafts")
    for table in tenant_tables:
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
        "Organization Administrator": ("vendor.read", "vendor.manage", "ai.use"),
        "Auditor": ("vendor.read",),
        "Member": ("vendor.read",),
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

    for table in ("ai_drafts", "vendor_assessments", "vendors"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    op.drop_index("ix_ai_drafts_tenant_user", table_name="ai_drafts")
    op.drop_index("ix_ai_drafts_tenant_created_at", table_name="ai_drafts")
    op.drop_table("ai_drafts")
    op.drop_index("ix_vendor_assessments_vendor_id", table_name="vendor_assessments")
    op.drop_index("ix_vendor_assessments_tenant_vendor", table_name="vendor_assessments")
    op.drop_table("vendor_assessments")
    op.drop_index("ix_vendors_tenant_owner", table_name="vendors")
    op.drop_index("ix_vendors_tenant_criticality", table_name="vendors")
    op.drop_index("ix_vendors_tenant_status", table_name="vendors")
    op.drop_table("vendors")
