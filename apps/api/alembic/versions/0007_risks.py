"""Add Phase 3 risk register, scoring, control links and treatment plans.

Revision ID: 0007_risks
Revises: 0006_isms_controls
Create Date: 2026-12-25
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_risks"
down_revision: str | None = "0006_isms_controls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("risk.read", "View risks, risk control links and treatment plans."),
    ("risk.manage", "Create and update risks, control links and treatment plans."),
)

RISK_STATUSES = (
    "'identified', 'assessing', 'treatment_planned', 'in_treatment', 'accepted', 'closed'"
)
TREATMENT_STATUSES = "'planned', 'in_progress', 'completed', 'cancelled'"
RELATIONSHIP_TYPES = "'mitigating', 'detective', 'supporting'"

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
        "risk_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_risk_categories_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_categories"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_risk_categories_tenant_name"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_risk_categories_tenant_id_id"),
    )

    op.create_table(
        "risks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("risk_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("risk_statement", sa.Text(), nullable=False),
        sa.Column("cause", sa.Text(), nullable=True),
        sa.Column("event", sa.Text(), nullable=True),
        sa.Column("consequence", sa.Text(), nullable=True),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
        sa.Column("treatment_option", sa.String(length=20), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="identified", nullable=False),
        sa.Column("inherent_likelihood", sa.SmallInteger(), nullable=False),
        sa.Column("inherent_impact", sa.SmallInteger(), nullable=False),
        sa.Column("inherent_score", sa.SmallInteger(), nullable=False),
        sa.Column("residual_likelihood", sa.SmallInteger(), nullable=True),
        sa.Column("residual_impact", sa.SmallInteger(), nullable=True),
        sa.Column("residual_score", sa.SmallInteger(), nullable=True),
        sa.Column(
            "scoring_model_version",
            sa.String(length=64),
            server_default="likelihood-impact-v1",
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
            "risk_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'",
            name="ck_risks_code_format",
        ),
        sa.CheckConstraint(f"status IN ({RISK_STATUSES})", name="ck_risks_status_valid"),
        sa.CheckConstraint(
            "treatment_option IS NULL OR treatment_option IN "
            "('avoid', 'mitigate', 'transfer', 'accept')",
            name="ck_risks_treatment_option_valid",
        ),
        sa.CheckConstraint(
            "inherent_likelihood BETWEEN 1 AND 5 AND inherent_impact BETWEEN 1 AND 5",
            name="ck_risks_inherent_values_valid",
        ),
        sa.CheckConstraint(
            "inherent_score = inherent_likelihood * inherent_impact",
            name="ck_risks_inherent_score_matches",
        ),
        sa.CheckConstraint(
            "((residual_likelihood IS NULL AND residual_impact IS NULL "
            "AND residual_score IS NULL) OR (residual_likelihood BETWEEN 1 AND 5 "
            "AND residual_impact BETWEEN 1 AND 5 "
            "AND residual_score = residual_likelihood * residual_impact))",
            name="ck_risks_residual_pair_score",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_risks_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["risk_categories.tenant_id", "risk_categories.id"],
            name="fk_risks_tenant_category",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risks_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risks"),
        sa.UniqueConstraint("tenant_id", "risk_code", name="uq_risks_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_risks_tenant_id_id"),
    )
    op.create_index("ix_risks_tenant_status", "risks", ["tenant_id", "status"])
    op.create_index("ix_risks_tenant_owner", "risks", ["tenant_id", "owner_membership_id"])

    op.create_table(
        "risk_controls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("risk_id", sa.Uuid(), nullable=False),
        sa.Column("control_id", sa.Uuid(), nullable=False),
        sa.Column(
            "relationship_type",
            sa.String(length=20),
            server_default="mitigating",
            nullable=False,
        ),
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
            f"relationship_type IN ({RELATIONSHIP_TYPES})",
            name="ck_risk_controls_relationship_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_risk_controls_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_controls_tenant_risk",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_risk_controls_tenant_control",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_controls"),
        sa.UniqueConstraint(
            "tenant_id",
            "risk_id",
            "control_id",
            name="uq_risk_controls_risk_control",
        ),
    )
    op.create_index("ix_risk_controls_control_id", "risk_controls", ["control_id"])

    op.create_table(
        "risk_treatments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("risk_id", sa.Uuid(), nullable=False),
        sa.Column("treatment_description", sa.Text(), nullable=False),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="planned", nullable=False),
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
            f"status IN ({TREATMENT_STATUSES})",
            name="ck_risk_treatments_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_risk_treatments_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_treatments_tenant_risk",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_treatments_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_treatments"),
    )
    op.create_index("ix_risk_treatments_risk_id", "risk_treatments", ["risk_id"])
    op.create_index("ix_risk_treatments_tenant_status", "risk_treatments", ["tenant_id", "status"])

    op.create_table(
        "risk_status_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("risk_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=24), nullable=True),
        sa.Column("to_status", sa.String(length=24), nullable=False),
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
            f"to_status IN ({RISK_STATUSES})",
            name="ck_risk_status_history_to_valid",
        ),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({RISK_STATUSES})",
            name="ck_risk_status_history_from_valid",
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'treatment')",
            name="ck_risk_status_history_source_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_risk_status_history_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_status_history_tenant_risk",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "changed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_status_history_tenant_changed_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_status_history"),
    )
    op.create_index(
        "ix_risk_status_history_risk_changed_at",
        "risk_status_history",
        ["risk_id", "changed_at"],
    )

    for table in (
        "risk_categories",
        "risks",
        "risk_controls",
        "risk_treatments",
        "risk_status_history",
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
        "Auditor": ("risk.read",),
        "Member": ("risk.read",),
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
        "risk_status_history",
        "risk_treatments",
        "risk_controls",
        "risks",
        "risk_categories",
    ):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    op.drop_index("ix_risk_status_history_risk_changed_at", table_name="risk_status_history")
    op.drop_table("risk_status_history")
    op.drop_index("ix_risk_treatments_tenant_status", table_name="risk_treatments")
    op.drop_index("ix_risk_treatments_risk_id", table_name="risk_treatments")
    op.drop_table("risk_treatments")
    op.drop_index("ix_risk_controls_control_id", table_name="risk_controls")
    op.drop_table("risk_controls")
    op.drop_index("ix_risks_tenant_owner", table_name="risks")
    op.drop_index("ix_risks_tenant_status", table_name="risks")
    op.drop_table("risks")
    op.drop_table("risk_categories")
