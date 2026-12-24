"""Tighten Phase 1 RLS policies and audit actor links.

Revision ID: 0003_phase1_hardening
Revises: 0002_identity_tenancy_audit
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_phase1_hardening"
down_revision: str | None = "0002_identity_tenancy_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_organization_memberships_tenant_id_user",
        "organization_memberships",
        ["tenant_id", "id", "user_id"],
    )
    op.create_check_constraint(
        "actor_pair_valid",
        "audit_events",
        "(actor_user_id IS NULL) = (actor_membership_id IS NULL)",
    )
    op.drop_constraint(
        "fk_audit_events_tenant_actor_membership", "audit_events", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_audit_events_tenant_actor_membership_user",
        "audit_events",
        "organization_memberships",
        ["tenant_id", "actor_membership_id", "actor_user_id"],
        ["tenant_id", "id", "user_id"],
        ondelete="RESTRICT",
    )

    op.execute("DROP POLICY member_read ON organizations")
    op.execute(
        """
        CREATE POLICY member_read ON organizations
        FOR SELECT
        USING (
            app_current_tenant_id() IS NULL
            AND EXISTS (
                SELECT 1
                FROM organization_memberships m
                WHERE m.tenant_id = organizations.id
                  AND m.user_id = app_current_user_id()
                  AND m.status = 'active'
            )
        )
        """
    )
    op.execute("DROP POLICY own_memberships ON organization_memberships")
    op.execute(
        """
        CREATE POLICY own_memberships ON organization_memberships
        FOR SELECT
        USING (
            app_current_tenant_id() IS NULL
            AND user_id = app_current_user_id()
        )
        """
    )
    op.execute("DROP POLICY tenant_insert ON audit_events")
    op.execute(
        """
        CREATE POLICY tenant_insert ON audit_events
        FOR INSERT
        WITH CHECK (
            tenant_id = app_current_tenant_id()
            AND actor_user_id = app_current_user_id()
            AND actor_membership_id IS NOT NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY tenant_insert ON audit_events")
    op.execute(
        """
        CREATE POLICY tenant_insert ON audit_events
        FOR INSERT
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )
    op.execute("DROP POLICY own_memberships ON organization_memberships")
    op.execute(
        """
        CREATE POLICY own_memberships ON organization_memberships
        FOR SELECT
        USING (user_id = app_current_user_id())
        """
    )
    op.execute("DROP POLICY member_read ON organizations")
    op.execute(
        """
        CREATE POLICY member_read ON organizations
        FOR SELECT
        USING (
            EXISTS (
                SELECT 1
                FROM organization_memberships m
                WHERE m.tenant_id = organizations.id
                  AND m.user_id = app_current_user_id()
                  AND m.status = 'active'
            )
        )
        """
    )

    op.drop_constraint(
        "fk_audit_events_tenant_actor_membership_user", "audit_events", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_audit_events_tenant_actor_membership",
        "audit_events",
        "organization_memberships",
        ["tenant_id", "actor_membership_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint("actor_pair_valid", "audit_events", type_="check")
    op.drop_constraint(
        "uq_organization_memberships_tenant_id_user",
        "organization_memberships",
        type_="unique",
    )
