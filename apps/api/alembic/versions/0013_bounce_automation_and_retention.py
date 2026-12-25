"""Add bounce report deduplication, suppression clear details and reminder queue.

Revision ID: 0013_bounce_automation
Revises: 0012_email_suppression_override
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013_bounce_automation"
down_revision: str | None = "0012_email_suppression_override"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "failed_email_addresses",
        sa.Column("suppression_cleared_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "failed_email_addresses",
        sa.Column("suppression_cleared_by_membership_id", sa.Uuid(), nullable=True),
    )
    op.create_check_constraint(
        "suppression_cleared_pair_valid",
        "failed_email_addresses",
        "(suppression_cleared_at IS NULL) = (suppression_cleared_by_membership_id IS NULL)",
    )
    op.create_foreign_key(
        "fk_failed_email_addresses_tenant_cleared_by",
        "failed_email_addresses",
        "organization_memberships",
        ["tenant_id", "suppression_cleared_by_membership_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.execute(
        """
        CREATE POLICY email_worker ON failed_email_addresses
        USING (current_setting('app.email_worker', true) = 'on')
        WITH CHECK (current_setting('app.email_worker', true) = 'on')
        """
    )
    op.execute(
        """
        CREATE POLICY email_worker ON organization_invitations
        FOR SELECT
        USING (current_setting('app.email_worker', true) = 'on')
        """
    )

    op.create_table(
        "email_bounce_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("external_event_id", sa.String(length=128), nullable=False),
        sa.Column("invitation_id", sa.Uuid(), nullable=False),
        sa.Column("bounce_type", sa.String(length=10), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("bounce_type IN ('hard', 'soft')", name="bounce_type_valid"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_email_bounce_reports_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invitation_id"],
            ["organization_invitations.tenant_id", "organization_invitations.id"],
            name="fk_email_bounce_reports_tenant_invitation",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "tenant_id", "external_event_id", name="uq_email_bounce_reports_tenant_event"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_email_bounce_reports"),
    )
    op.create_index(
        "ix_email_bounce_reports_tenant_received",
        "email_bounce_reports",
        ["tenant_id", "received_at"],
    )
    op.create_index("ix_email_bounce_reports_received_at", "email_bounce_reports", ["received_at"])
    op.execute("ALTER TABLE email_bounce_reports ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE email_bounce_reports FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON email_bounce_reports
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )
    op.execute(
        """
        CREATE POLICY email_worker ON email_bounce_reports
        USING (current_setting('app.email_worker', true) = 'on')
        WITH CHECK (current_setting('app.email_worker', true) = 'on')
        """
    )

    op.create_table(
        "invitation_email_reminders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("invitation_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('pending', 'processing', 'sent', 'failed', 'cancelled')",
            name="status_valid",
        ),
        sa.CheckConstraint("attempts >= 0", name="attempts_valid"),
        sa.CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="sent_at_valid"),
        sa.CheckConstraint(
            "(status = 'processing') = (locked_at IS NOT NULL)", name="locked_at_valid"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_invitation_email_reminders_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invitation_id"],
            ["organization_invitations.tenant_id", "organization_invitations.id"],
            name="fk_invitation_email_reminders_tenant_invitation",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("invitation_id", name="uq_invitation_email_reminders_invitation_id"),
        sa.PrimaryKeyConstraint("id", name="pk_invitation_email_reminders"),
    )
    op.create_index(
        "ix_invitation_email_reminders_status_next_attempt",
        "invitation_email_reminders",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "ix_invitation_email_reminders_tenant_invitation",
        "invitation_email_reminders",
        ["tenant_id", "invitation_id"],
    )
    op.execute("ALTER TABLE invitation_email_reminders ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitation_email_reminders FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON invitation_email_reminders
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )
    op.execute(
        """
        CREATE POLICY email_worker ON invitation_email_reminders
        USING (current_setting('app.email_worker', true) = 'on')
        WITH CHECK (current_setting('app.email_worker', true) = 'on')
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS email_worker ON invitation_email_reminders")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON invitation_email_reminders")
    op.drop_table("invitation_email_reminders")
    op.execute("DROP POLICY IF EXISTS email_worker ON email_bounce_reports")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON email_bounce_reports")
    op.drop_table("email_bounce_reports")
    op.execute("DROP POLICY IF EXISTS email_worker ON organization_invitations")
    op.execute("DROP POLICY IF EXISTS email_worker ON failed_email_addresses")
    op.execute(
        "ALTER TABLE failed_email_addresses "
        "DROP CONSTRAINT fk_failed_email_addresses_tenant_cleared_by"
    )
    op.execute(
        "ALTER TABLE failed_email_addresses "
        "DROP CONSTRAINT ck_failed_email_addresses_suppression_cleared_pair_valid"
    )
    op.drop_column("failed_email_addresses", "suppression_cleared_by_membership_id")
    op.drop_column("failed_email_addresses", "suppression_cleared_at")
