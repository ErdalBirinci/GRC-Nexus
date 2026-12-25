"""Add Phase 2 ISMS framework catalog, controls, assessments, history and SoA.

Revision ID: 0006_isms_controls
Revises: 0005_organization_invitations
Create Date: 2026-12-25
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_isms_controls"
down_revision: str | None = "0005_organization_invitations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("framework.read", "View framework and requirement catalog entries."),
    ("control.read", "View controls, mappings, assessments and the SoA."),
    ("control.manage", "Create and update controls, mappings and SoA entries."),
    ("assessment.manage", "Record control assessments."),
    ("soa.export", "Export the Statement of Applicability."),
)

CONTROL_STATUSES = (
    "'not_assessed', 'planned', 'in_progress', 'implemented', 'not_applicable', 'needs_improvement'"
)

# role_permissions and roles use FORCE RLS. A table-owning migration role must
# temporarily bypass those policies to grant permissions across tenants.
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

    op.create_table(
        "frameworks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("publisher", sa.String(length=200), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("jurisdiction", sa.String(length=120), nullable=True),
        sa.Column("source_url", sa.String(length=500), nullable=True),
        sa.Column("license_notes", sa.String(length=1000), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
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
            "status IN ('active', 'draft', 'retired')", name="ck_frameworks_status_valid"
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from",
            name="ck_frameworks_effective_dates_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["organizations.id"], name="fk_frameworks_tenant_id", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_frameworks"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_frameworks_tenant_code"),
    )
    op.create_index("ix_frameworks_tenant_status", "frameworks", ["tenant_id", "status"])

    op.create_table(
        "requirements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
        sa.Column("framework_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description_or_summary", sa.Text(), nullable=False),
        sa.Column("source_reference", sa.String(length=255), nullable=False),
        sa.Column("applicability_notes", sa.Text(), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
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
            "status IN ('active', 'draft', 'retired')", name="ck_requirements_status_valid"
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from",
            name="ck_requirements_effective_dates_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_requirements_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["framework_id"],
            ["frameworks.id"],
            name="fk_requirements_framework_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_requirements"),
        sa.UniqueConstraint(
            "framework_id", "requirement_code", name="uq_requirements_framework_code"
        ),
    )
    op.create_index("ix_requirements_framework_id", "requirements", ["framework_id"])

    op.create_table(
        "controls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("control_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("control_domain", sa.String(length=120), nullable=True),
        sa.Column("control_type", sa.String(length=60), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
        sa.Column(
            "implementation_status",
            sa.String(length=32),
            server_default="not_assessed",
            nullable=False,
        ),
        sa.Column("review_date", sa.Date(), nullable=True),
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
            "control_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'",
            name="ck_controls_code_format",
        ),
        sa.CheckConstraint(
            f"implementation_status IN ({CONTROL_STATUSES})",
            name="ck_controls_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["organizations.id"], name="fk_controls_tenant_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_controls_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_controls"),
        sa.UniqueConstraint("tenant_id", "control_code", name="uq_controls_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_controls_tenant_id_id"),
    )
    op.create_index("ix_controls_tenant_status", "controls", ["tenant_id", "implementation_status"])
    op.create_index("ix_controls_tenant_owner", "controls", ["tenant_id", "owner_membership_id"])

    op.create_table(
        "control_requirement_mappings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("control_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("mapping_type", sa.String(length=20), server_default="direct", nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("confidence", sa.String(length=20), server_default="medium", nullable=False),
        sa.Column(
            "review_status", sa.String(length=20), server_default="unreviewed", nullable=False
        ),
        sa.Column("source_reference", sa.String(length=255), nullable=True),
        sa.Column("reviewed_by_membership_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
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
            "mapping_type IN ('direct', 'partial', 'supporting')",
            name="ck_control_requirement_mappings_type_valid",
        ),
        sa.CheckConstraint(
            "confidence IN ('high', 'medium', 'low')",
            name="ck_control_requirement_mappings_confidence_valid",
        ),
        sa.CheckConstraint(
            "review_status IN ('unreviewed', 'reviewed', 'rejected')",
            name="ck_control_requirement_mappings_review_valid",
        ),
        sa.CheckConstraint(
            "(review_status = 'unreviewed') = (reviewed_by_membership_id IS NULL)",
            name="ck_control_requirement_mappings_reviewer_pair",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_control_requirement_mappings_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_control_requirement_mappings_tenant_control",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_control_requirement_mappings_requirement_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reviewed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_control_requirement_mappings_tenant_reviewer",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_control_requirement_mappings"),
        sa.UniqueConstraint(
            "tenant_id",
            "control_id",
            "requirement_id",
            name="uq_control_requirement_mappings_control_requirement",
        ),
    )
    op.create_index(
        "ix_control_requirement_mappings_requirement_id",
        "control_requirement_mappings",
        ["requirement_id"],
    )

    op.create_table(
        "control_assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("control_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_date", sa.Date(), nullable=False),
        sa.Column("assessor_membership_id", sa.Uuid(), nullable=False),
        sa.Column("result", sa.String(length=32), nullable=False),
        sa.Column("scope", sa.String(length=500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("next_review_date", sa.Date(), nullable=True),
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
            f"result IN ({CONTROL_STATUSES})", name="ck_control_assessments_result_valid"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_control_assessments_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_control_assessments_tenant_control",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assessor_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_control_assessments_tenant_assessor",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_control_assessments"),
    )
    op.create_index(
        "ix_control_assessments_control_date",
        "control_assessments",
        ["control_id", "assessment_date"],
    )

    op.create_table(
        "control_status_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("control_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("changed_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=20), server_default="manual", nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            f"to_status IN ({CONTROL_STATUSES})", name="ck_control_status_history_to_valid"
        ),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({CONTROL_STATUSES})",
            name="ck_control_status_history_from_valid",
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'assessment')",
            name="ck_control_status_history_source_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_control_status_history_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_control_status_history_tenant_control",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "changed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_control_status_history_tenant_changed_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_control_status_history"),
    )
    op.create_index(
        "ix_control_status_history_control_changed_at",
        "control_status_history",
        ["control_id", "changed_at"],
    )

    op.create_table(
        "soa_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column(
            "applicability",
            sa.String(length=24),
            server_default="not_assessed",
            nullable=False,
        ),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("approval_status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("approved_by_membership_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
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
            "applicability IN ('not_assessed', 'applicable', 'not_applicable')",
            name="ck_soa_entries_applicability_valid",
        ),
        sa.CheckConstraint(
            "approval_status IN ('draft', 'approved', 'rejected')",
            name="ck_soa_entries_approval_status_valid",
        ),
        sa.CheckConstraint(
            "(approval_status = 'approved') = (approved_by_membership_id IS NOT NULL) "
            "AND (approval_status = 'approved') = (approved_at IS NOT NULL)",
            name="ck_soa_entries_approval_pair",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_soa_entries_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name="fk_soa_entries_requirement_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "approved_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_soa_entries_tenant_approver",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_soa_entries"),
        sa.UniqueConstraint(
            "tenant_id", "requirement_id", name="uq_soa_entries_tenant_requirement"
        ),
    )
    op.create_index("ix_soa_entries_requirement_id", "soa_entries", ["requirement_id"])

    for table in ("frameworks", "requirements"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY catalog_read ON {table}
            FOR SELECT
            USING (tenant_id IS NULL OR tenant_id = app_current_tenant_id())
            """
        )
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    for table in (
        "controls",
        "control_requirement_mappings",
        "control_assessments",
        "control_status_history",
        "soa_entries",
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    grants = {
        "Organization Administrator": tuple(code for code, _ in NEW_PERMISSIONS),
        "Auditor": ("framework.read", "control.read", "soa.export"),
        "Member": ("framework.read", "control.read"),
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

    for table in (
        "soa_entries",
        "control_status_history",
        "control_assessments",
        "control_requirement_mappings",
        "controls",
        "requirements",
        "frameworks",
    ):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"DROP POLICY IF EXISTS catalog_read ON {table}")

    op.drop_index("ix_soa_entries_requirement_id", table_name="soa_entries")
    op.drop_table("soa_entries")
    op.drop_index(
        "ix_control_status_history_control_changed_at", table_name="control_status_history"
    )
    op.drop_table("control_status_history")
    op.drop_index("ix_control_assessments_control_date", table_name="control_assessments")
    op.drop_table("control_assessments")
    op.drop_index(
        "ix_control_requirement_mappings_requirement_id",
        table_name="control_requirement_mappings",
    )
    op.drop_table("control_requirement_mappings")
    op.drop_index("ix_controls_tenant_owner", table_name="controls")
    op.drop_index("ix_controls_tenant_status", table_name="controls")
    op.drop_table("controls")
    op.drop_index("ix_requirements_framework_id", table_name="requirements")
    op.drop_table("requirements")
    op.drop_index("ix_frameworks_tenant_status", table_name="frameworks")
    op.drop_table("frameworks")
