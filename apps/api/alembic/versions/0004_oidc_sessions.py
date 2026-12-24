"""Add OIDC login transactions, user sessions and platform authentication audit.

Revision ID: 0004_oidc_sessions
Revises: 0003_phase1_hardening
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_oidc_sessions"
down_revision: str | None = "0003_phase1_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "oidc_login_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column("nonce", sa.String(length=255), nullable=False),
        sa.Column("code_verifier", sa.String(length=128), nullable=False),
        sa.Column("redirect_uri", sa.String(length=2048), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_oidc_login_transactions_expiry_after_creation",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_oidc_login_transactions"),
        sa.UniqueConstraint("token_hash", name="uq_oidc_login_transactions_token_hash"),
    )
    op.create_index(
        "ix_oidc_login_transactions_expires_at",
        "oidc_login_transactions",
        ["expires_at"],
    )

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=20), nullable=True),
        sa.CheckConstraint(
            "expires_at > created_at", name="ck_user_sessions_expiry_after_creation"
        ),
        sa.CheckConstraint(
            "(revoked_at IS NULL) = (revoked_reason IS NULL)",
            name="ck_user_sessions_revocation_pair_valid",
        ),
        sa.CheckConstraint(
            "revoked_reason IS NULL OR revoked_reason IN "
            "('logout', 'user_disabled', 'idle_timeout', 'expired')",
            name="ck_user_sessions_revoked_reason_valid",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_sessions_user_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_user_sessions_token_hash"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index("ix_user_sessions_expires_at", "user_sessions", ["expires_at"])

    op.drop_constraint("actor_pair_valid", "audit_events", type_="check")
    op.create_check_constraint(
        "actor_pair_valid",
        "audit_events",
        "(actor_membership_id IS NULL OR actor_user_id IS NOT NULL) "
        "AND (tenant_id IS NULL OR (actor_user_id IS NOT NULL "
        "AND actor_membership_id IS NOT NULL))",
    )
    op.execute(
        """
        CREATE POLICY auth_event_insert ON audit_events
        FOR INSERT
        WITH CHECK (
            tenant_id IS NULL
            AND actor_membership_id IS NULL
            AND action IN ('auth.login_succeeded', 'auth.login_failed', 'auth.logout')
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY auth_event_insert ON audit_events")

    op.drop_index("ix_user_sessions_expires_at", table_name="user_sessions")
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_index("ix_oidc_login_transactions_expires_at", table_name="oidc_login_transactions")
    op.drop_table("oidc_login_transactions")

    op.execute("ALTER TABLE audit_events DISABLE ROW LEVEL SECURITY")
    op.execute(
        """
        DELETE FROM audit_events
        WHERE tenant_id IS NULL
          AND actor_membership_id IS NULL
          AND action IN ('auth.login_succeeded', 'auth.login_failed', 'auth.logout')
        """
    )
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events FORCE ROW LEVEL SECURITY")

    op.drop_constraint("actor_pair_valid", "audit_events", type_="check")
    op.create_check_constraint(
        "actor_pair_valid",
        "audit_events",
        "(actor_user_id IS NULL) = (actor_membership_id IS NULL)",
    )
