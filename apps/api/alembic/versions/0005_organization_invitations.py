"""Add tenant-scoped user invitations and OIDC login transaction binding.

Revision ID: 0005_organization_invitations
Revises: 0004_oidc_sessions
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_organization_invitations"
down_revision: str | None = "0004_oidc_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("invited_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('pending', 'accepted', 'revoked', 'expired')",
            name="ck_organization_invitations_status_valid",
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_organization_invitations_expiry_after_creation",
        ),
        sa.CheckConstraint(
            "(status = 'accepted') = (accepted_at IS NOT NULL)",
            name="ck_organization_invitations_accepted_at_valid",
        ),
        sa.CheckConstraint(
            "(status = 'revoked') = (revoked_at IS NOT NULL)",
            name="ck_organization_invitations_revoked_at_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_invitations_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "role_id"],
            ["roles.tenant_id", "roles.id"],
            name="fk_organization_invitations_tenant_role",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invited_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_organization_invitations_tenant_inviter",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organization_invitations"),
        sa.UniqueConstraint("token_hash", name="uq_organization_invitations_token_hash"),
    )
    op.create_index(
        "ix_organization_invitations_tenant_status",
        "organization_invitations",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_organization_invitations_tenant_email",
        "organization_invitations",
        ["tenant_id", "email"],
    )
    op.create_index(
        "ix_organization_invitations_expires_at",
        "organization_invitations",
        ["expires_at"],
    )
    op.create_index(
        "uq_organization_invitations_pending_email",
        "organization_invitations",
        ["tenant_id", "email"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    op.add_column(
        "oidc_login_transactions",
        sa.Column("invitation_token_hash", sa.String(length=64), nullable=True),
    )

    op.execute("ALTER TABLE organization_invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organization_invitations FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON organization_invitations
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )
    op.execute(
        """
        CREATE POLICY invitation_token_accept ON organization_invitations
        FOR SELECT
        USING (
            status = 'pending'
            AND token_hash = NULLIF(current_setting('app.invitation_token_hash', true), '')
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY invitation_token_accept ON organization_invitations")
    op.execute("DROP POLICY tenant_isolation ON organization_invitations")
    op.drop_column("oidc_login_transactions", "invitation_token_hash")
    op.drop_index(
        "uq_organization_invitations_pending_email",
        table_name="organization_invitations",
    )
    op.drop_index(
        "ix_organization_invitations_expires_at",
        table_name="organization_invitations",
    )
    op.drop_index(
        "ix_organization_invitations_tenant_email",
        table_name="organization_invitations",
    )
    op.drop_index(
        "ix_organization_invitations_tenant_status",
        table_name="organization_invitations",
    )
    op.drop_table("organization_invitations")
