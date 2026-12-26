"""Add notifications and approval workflow tables.

Revision ID: 0020_notifications_approvals
Revises: 0017_reporting
Create Date: 2026-12-26
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020_notifications_approvals"
down_revision: str | None = "0019_assets_risk_acceptance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (("approval.decide", "Request, review and decide approval requests."),)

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
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_membership_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=True),
        sa.Column("link_path", sa.String(length=255), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        sa.CheckConstraint("btrim(body) <> ''", name="body_not_blank"),
        sa.CheckConstraint(
            "category IS NULL OR category ~ '^[a-z][a-z0-9_.-]{0,31}$'",
            name="category_format",
        ),
        sa.CheckConstraint(
            "link_path IS NULL OR link_path LIKE '/%'",
            name="link_path_format",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_notifications_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "recipient_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_notifications_tenant_recipient",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_notifications_tenant_id_id"),
    )
    op.create_index(
        "ix_notifications_tenant_recipient_created",
        "notifications",
        ["tenant_id", "recipient_membership_id", "created_at"],
    )

    op.create_table(
        "approval_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("requested_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("decided_by_membership_id", sa.Uuid(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "resource_type IN ('document', 'evidence', 'risk_acceptance', 'vendor', 'asset')",
            name="resource_type_valid",
        ),
        sa.CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        sa.CheckConstraint("btrim(reason) <> ''", name="reason_not_blank"),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL AND decided_by_membership_id IS NULL)",
            name="pending_decision_pair_valid",
        ),
        sa.CheckConstraint(
            "(decided_at IS NULL) = (decided_by_membership_id IS NULL)",
            name="decider_pair_valid",
        ),
        sa.CheckConstraint(
            "status = 'pending' OR (decision_note IS NOT NULL AND btrim(decision_note) <> '')",
            name="decision_note_required",
        ),
        sa.CheckConstraint(
            "decided_by_membership_id IS NULL OR "
            "decided_by_membership_id <> requested_by_membership_id",
            name="self_approval_forbidden",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_approval_requests_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "requested_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_approval_requests_tenant_requester",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "decided_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_approval_requests_tenant_decider",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_approval_requests"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_approval_requests_tenant_id_id"),
    )
    op.create_index(
        "ix_approval_requests_tenant_status_created",
        "approval_requests",
        ["tenant_id", "status", "created_at"],
    )
    op.create_index(
        "ix_approval_requests_tenant_resource",
        "approval_requests",
        ["tenant_id", "resource_type", "resource_id"],
    )
    op.create_index(
        "ix_approval_requests_tenant_requester",
        "approval_requests",
        ["tenant_id", "requested_by_membership_id"],
    )

    for table in ("notifications", "approval_requests"):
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
                WHERE r.name = :role_name AND p.code = :code
                ON CONFLICT DO NOTHING
                """
            ).bindparams(role_name="Organization Administrator", code=code)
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
    op.drop_table("approval_requests")
    op.drop_table("notifications")
