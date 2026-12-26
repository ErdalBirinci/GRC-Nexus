"""Add privacy operations tables (RoPA, DPIA, data subject requests) and permissions.

Revision ID: 0025_privacy_operations
Revises: 0024_integration_hub
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0025_privacy_operations"
down_revision: str | None = "0024_integration_hub"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("privacy.read", "View processing activities, DPIAs and data subject requests."),
    (
        "privacy.manage",
        "Create and update processing activities, DPIAs and data subject requests.",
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
        "processing_activities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("activity_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("lawful_basis", sa.String(length=32), nullable=False),
        sa.Column(
            "controller_role", sa.String(length=24), server_default="controller", nullable=False
        ),
        sa.Column("special_category_data", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("data_subject_categories", sa.Text(), nullable=False),
        sa.Column("personal_data_categories", sa.Text(), nullable=False),
        sa.Column("systems", sa.Text(), nullable=True),
        sa.Column("retention_period", sa.String(length=200), nullable=False),
        sa.Column("transfer_mechanism", sa.String(length=200), nullable=True),
        sa.Column("vendor_id", sa.Uuid(), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("last_reviewed_at", sa.Date(), nullable=True),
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
        sa.CheckConstraint(
            "activity_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"
        ),
        sa.CheckConstraint("name <> ''", name="name_not_blank"),
        sa.CheckConstraint("purpose <> ''", name="purpose_not_blank"),
        sa.CheckConstraint("data_subject_categories <> ''", name="data_subjects_not_blank"),
        sa.CheckConstraint("personal_data_categories <> ''", name="personal_data_not_blank"),
        sa.CheckConstraint("retention_period <> ''", name="retention_not_blank"),
        sa.CheckConstraint(
            "lawful_basis IN ('consent', 'contract', 'legal_obligation', 'vital_interests', "
            "'public_task', 'legitimate_interests')",
            name="lawful_basis_valid",
        ),
        sa.CheckConstraint(
            "controller_role IN ('controller', 'joint_controller', 'processor')",
            name="controller_role_valid",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'under_review', 'retired')", name="status_valid"
        ),
        sa.CheckConstraint(
            "next_review_at IS NULL OR last_reviewed_at IS NULL "
            "OR next_review_at >= last_reviewed_at",
            name="review_dates_ordered",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_processing_activities_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            name="fk_processing_activities_tenant_vendor",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_processing_activities_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_processing_activities"),
        sa.UniqueConstraint(
            "tenant_id", "activity_code", name="uq_processing_activities_tenant_code"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_processing_activities_tenant_id_id"),
    )
    op.create_index(
        "ix_processing_activities_tenant_status",
        "processing_activities",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_processing_activities_tenant_vendor",
        "processing_activities",
        ["tenant_id", "vendor_id"],
    )
    op.create_index(
        "ix_processing_activities_tenant_owner",
        "processing_activities",
        ["tenant_id", "owner_membership_id"],
    )

    op.create_table(
        "dpias",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("processing_activity_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="screening", nullable=False),
        sa.Column("screening_outcome", sa.String(length=24), nullable=False),
        sa.Column("risk_rating", sa.String(length=20), nullable=False),
        sa.Column("necessity_assessment", sa.Text(), nullable=False),
        sa.Column("risk_description", sa.Text(), nullable=False),
        sa.Column("mitigation_measures", sa.Text(), nullable=True),
        sa.Column("residual_risk_rating", sa.String(length=20), nullable=True),
        sa.Column("dpo_opinion", sa.Text(), nullable=True),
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
        sa.CheckConstraint("title <> ''", name="title_not_blank"),
        sa.CheckConstraint("necessity_assessment <> ''", name="necessity_not_blank"),
        sa.CheckConstraint("risk_description <> ''", name="risk_not_blank"),
        sa.CheckConstraint(
            "status IN ('screening', 'in_progress', 'pending_dpo', 'approved', 'rejected')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "screening_outcome IN ('not_required', 'required', 'prior_consultation')",
            name="screening_valid",
        ),
        sa.CheckConstraint(
            "risk_rating IN ('low', 'medium', 'high', 'critical')", name="risk_rating_valid"
        ),
        sa.CheckConstraint(
            "residual_risk_rating IS NULL OR residual_risk_rating IN "
            "('low', 'medium', 'high', 'critical')",
            name="residual_rating_valid",
        ),
        sa.CheckConstraint(
            "status NOT IN ('approved', 'rejected') OR "
            "(dpo_opinion IS NOT NULL AND btrim(dpo_opinion) <> '')",
            name="dpo_opinion_required_for_decision",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_dpias_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            name="fk_dpias_tenant_activity",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_dpias_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dpias"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_dpias_tenant_id_id"),
    )
    op.create_index("ix_dpias_tenant_activity", "dpias", ["tenant_id", "processing_activity_id"])
    op.create_index("ix_dpias_tenant_status", "dpias", ["tenant_id", "status"])
    op.create_index("ix_dpias_tenant_creator", "dpias", ["tenant_id", "created_by_membership_id"])

    op.create_table(
        "data_subject_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("request_code", sa.String(length=64), nullable=False),
        sa.Column("request_type", sa.String(length=32), nullable=False),
        sa.Column("requester_name", sa.String(length=200), nullable=False),
        sa.Column("identity_verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("received_at", sa.Date(), nullable=False),
        sa.Column("due_at", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="received", nullable=False),
        sa.Column("processing_activity_id", sa.Uuid(), nullable=True),
        sa.Column("resolution_summary", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            "request_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"
        ),
        sa.CheckConstraint("requester_name <> ''", name="requester_not_blank"),
        sa.CheckConstraint(
            "request_type IN ('access', 'rectification', 'erasure', 'restriction', "
            "'portability', 'objection', 'automated_decision')",
            name="request_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('received', 'identity_verification', 'in_progress', "
            "'awaiting_processor', 'completed', 'rejected', 'withdrawn')",
            name="status_valid",
        ),
        sa.CheckConstraint("due_at >= received_at", name="due_after_received"),
        sa.CheckConstraint(
            "(status IN ('completed', 'rejected', 'withdrawn')) = (completed_at IS NOT NULL)",
            name="completed_pair_valid",
        ),
        sa.CheckConstraint(
            "status <> 'completed' OR "
            "(resolution_summary IS NOT NULL AND btrim(resolution_summary) <> '')",
            name="resolution_required_for_completion",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_data_subject_requests_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            name="fk_data_subject_requests_tenant_activity",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_data_subject_requests_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_data_subject_requests"),
        sa.UniqueConstraint(
            "tenant_id", "request_code", name="uq_data_subject_requests_tenant_code"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_data_subject_requests_tenant_id_id"),
    )
    op.create_index(
        "ix_data_subject_requests_tenant_status",
        "data_subject_requests",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_data_subject_requests_tenant_due", "data_subject_requests", ["tenant_id", "due_at"]
    )
    op.create_index(
        "ix_data_subject_requests_tenant_activity",
        "data_subject_requests",
        ["tenant_id", "processing_activity_id"],
    )
    op.create_index(
        "ix_data_subject_requests_tenant_creator",
        "data_subject_requests",
        ["tenant_id", "created_by_membership_id"],
    )

    for table in ("processing_activities", "dpias", "data_subject_requests"):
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
        "Organization Administrator": ("privacy.read", "privacy.manage"),
        "Auditor": ("privacy.read",),
        "Member": ("privacy.read",),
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

    for table in ("data_subject_requests", "dpias", "processing_activities"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    for index_name in (
        "ix_data_subject_requests_tenant_creator",
        "ix_data_subject_requests_tenant_activity",
        "ix_data_subject_requests_tenant_due",
        "ix_data_subject_requests_tenant_status",
    ):
        op.drop_index(index_name, table_name="data_subject_requests")
    op.drop_table("data_subject_requests")

    for index_name in (
        "ix_dpias_tenant_creator",
        "ix_dpias_tenant_status",
        "ix_dpias_tenant_activity",
    ):
        op.drop_index(index_name, table_name="dpias")
    op.drop_table("dpias")

    for index_name in (
        "ix_processing_activities_tenant_owner",
        "ix_processing_activities_tenant_vendor",
        "ix_processing_activities_tenant_status",
    ):
        op.drop_index(index_name, table_name="processing_activities")
    op.drop_table("processing_activities")
