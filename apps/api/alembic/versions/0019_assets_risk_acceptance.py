"""Add asset register and risk acceptance approval workflow.

Revision ID: 0019_assets_risk_acceptance
Revises: 0017_reporting
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0019_assets_risk_acceptance"
down_revision: str | None = "0018_security_gates"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("asset.read", "View the asset register and linked risks."),
    ("asset.manage", "Create and update assets in the asset register."),
    ("risk.accept", "Approve or reject requested risk acceptances."),
)

ASSET_TYPES = "'application', 'infrastructure', 'data', 'service', 'people', 'facility', 'other'"
ASSET_CRITICALITIES = "'low', 'medium', 'high', 'critical'"
ASSET_STATUSES = "'active', 'retired'"
ACCEPTANCE_STATUSES = "'pending', 'approved', 'rejected'"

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
        "assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("asset_type", sa.String(length=24), server_default="other", nullable=False),
        sa.Column("criticality", sa.String(length=20), server_default="medium", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint("asset_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        sa.CheckConstraint("name <> ''", name="name_not_blank"),
        sa.CheckConstraint(f"asset_type IN ({ASSET_TYPES})", name="type_valid"),
        sa.CheckConstraint(f"criticality IN ({ASSET_CRITICALITIES})", name="criticality_valid"),
        sa.CheckConstraint(f"status IN ({ASSET_STATUSES})", name="status_valid"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_assets_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_assets_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_assets"),
        sa.UniqueConstraint("tenant_id", "asset_code", name="uq_assets_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_assets_tenant_id_id"),
    )
    op.create_index("ix_assets_tenant_status", "assets", ["tenant_id", "status"])
    op.create_index("ix_assets_tenant_type", "assets", ["tenant_id", "asset_type"])
    op.create_index("ix_assets_tenant_owner", "assets", ["tenant_id", "owner_membership_id"])

    op.add_column("risks", sa.Column("asset_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_risks_tenant_asset",
        "risks",
        "assets",
        ["tenant_id", "asset_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_risks_asset_id", "risks", ["asset_id"])

    op.create_table(
        "risk_acceptances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("risk_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("justification", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("decided_by_membership_id", sa.Uuid(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(justification) <> ''", name="justification_not_blank"),
        sa.CheckConstraint(f"status IN ({ACCEPTANCE_STATUSES})", name="status_valid"),
        sa.CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL)", name="decided_time_pair_valid"
        ),
        sa.CheckConstraint(
            "(decided_at IS NULL) = (decided_by_membership_id IS NULL)",
            name="decided_by_pair_valid",
        ),
        sa.CheckConstraint(
            "decided_by_membership_id IS NULL OR "
            "decided_by_membership_id <> requested_by_membership_id",
            name="no_self_decision",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_risk_acceptances_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_acceptances_tenant_risk",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "requested_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_acceptances_tenant_requested_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "decided_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_acceptances_tenant_decided_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_acceptances"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_risk_acceptances_tenant_id_id"),
    )
    op.create_index(
        "ix_risk_acceptances_tenant_risk_status",
        "risk_acceptances",
        ["tenant_id", "risk_id", "status"],
    )
    op.create_index("ix_risk_acceptances_risk_id", "risk_acceptances", ["risk_id"])

    for table in ("assets", "risk_acceptances"):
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
        "Organization Administrator": ("asset.read", "asset.manage", "risk.accept"),
        "Auditor": ("asset.read", "risk.accept"),
        "Member": ("asset.read",),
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

    for table in ("risk_acceptances", "assets"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_index("ix_risk_acceptances_risk_id", table_name="risk_acceptances")
    op.drop_index("ix_risk_acceptances_tenant_risk_status", table_name="risk_acceptances")
    op.drop_table("risk_acceptances")
    op.drop_index("ix_risks_asset_id", table_name="risks")
    op.drop_constraint("fk_risks_tenant_asset", "risks", type_="foreignkey")
    op.drop_column("risks", "asset_id")
    op.drop_index("ix_assets_tenant_owner", table_name="assets")
    op.drop_index("ix_assets_tenant_type", table_name="assets")
    op.drop_index("ix_assets_tenant_status", table_name="assets")
    op.drop_table("assets")
