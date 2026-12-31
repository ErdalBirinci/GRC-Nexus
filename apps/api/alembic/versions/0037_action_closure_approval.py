"""Add two-person approval for corrective action closure.

Revision ID: 0037_action_closure_approval
Revises: 0036_audit_approval_links
Create Date: 2026-12-27
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0037_action_closure_approval"
down_revision: str | None = "0036_audit_approval_links"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_PERMISSIONS = (
    ("action.approve", "Approve or reject closure of completed corrective actions."),
)

_GRANT_ROLES = ("Organization Administrator", "Auditor")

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
    op.add_column(
        "actions", sa.Column("closure_requested_by_membership_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "actions", sa.Column("closure_requested_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "actions", sa.Column("closure_decided_by_membership_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "actions", sa.Column("closure_decided_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("actions", sa.Column("closure_note", sa.Text(), nullable=True))

    # Actions completed before this migration were not gated by a second approval.
    op.execute(
        "UPDATE actions SET closure_requested_by_membership_id = owner_membership_id, "
        "closure_requested_at = COALESCE(completed_at, updated_at), "
        "closure_decided_by_membership_id = owner_membership_id, "
        "closure_decided_at = COALESCE(completed_at, updated_at) "
        "WHERE status = 'completed'"
    )
    op.drop_constraint("status_valid", "actions", type_="check")
    op.create_check_constraint(
        "status_valid",
        "actions",
        "status IN ('open', 'in_progress', 'blocked', 'pending_approval', 'completed', "
        "'cancelled')",
    )
    op.create_check_constraint(
        "closure_request_pair_valid",
        "actions",
        "(closure_requested_by_membership_id IS NULL) = (closure_requested_at IS NULL)",
    )
    op.create_check_constraint(
        "closure_decision_pair_valid",
        "actions",
        "(closure_decided_by_membership_id IS NULL) = (closure_decided_at IS NULL)",
    )
    op.create_check_constraint(
        "pending_approval_state_valid",
        "actions",
        "status <> 'pending_approval' OR (closure_requested_at IS NOT NULL "
        "AND closure_decided_at IS NULL AND progress_percent = 100)",
    )
    op.create_check_constraint(
        "completed_decision_valid",
        "actions",
        "status <> 'completed' OR (closure_decided_at IS NOT NULL AND progress_percent = 100)",
    )
    op.create_check_constraint(
        "closure_note_not_blank",
        "actions",
        "closure_note IS NULL OR btrim(closure_note) <> ''",
    )
    op.create_foreign_key(
        "fk_actions_tenant_closure_requested_by",
        "actions",
        "organization_memberships",
        ["tenant_id", "closure_requested_by_membership_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_actions_tenant_closure_decided_by",
        "actions",
        "organization_memberships",
        ["tenant_id", "closure_decided_by_membership_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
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
        for role_name in _GRANT_ROLES:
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

    op.execute("UPDATE actions SET status = 'in_progress' WHERE status = 'pending_approval'")
    op.drop_constraint("fk_actions_tenant_closure_decided_by", "actions", type_="foreignkey")
    op.drop_constraint("fk_actions_tenant_closure_requested_by", "actions", type_="foreignkey")
    op.drop_constraint("closure_note_not_blank", "actions", type_="check")
    op.drop_constraint("completed_decision_valid", "actions", type_="check")
    op.drop_constraint("pending_approval_state_valid", "actions", type_="check")
    op.drop_constraint("closure_decision_pair_valid", "actions", type_="check")
    op.drop_constraint("closure_request_pair_valid", "actions", type_="check")
    op.drop_constraint("status_valid", "actions", type_="check")
    op.create_check_constraint(
        "status_valid",
        "actions",
        "status IN ('open', 'in_progress', 'blocked', 'completed', 'cancelled')",
    )
    op.drop_column("actions", "closure_note")
    op.drop_column("actions", "closure_decided_at")
    op.drop_column("actions", "closure_decided_by_membership_id")
    op.drop_column("actions", "closure_requested_at")
    op.drop_column("actions", "closure_requested_by_membership_id")
