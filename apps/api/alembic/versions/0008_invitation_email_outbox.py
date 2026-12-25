"""Add the persistent invitation email outbox.

Revision ID: 0008_invitation_email_outbox
Revises: 0007_risks
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_invitation_email_outbox"
down_revision: str | None = "0007_risks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_organization_invitations_tenant_id_id",
        "organization_invitations",
        ["tenant_id", "id"],
    )
    op.create_table(
        "invitation_email_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("invitation_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Integer(), server_default="1", nullable=False),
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
            name="ck_invitation_email_outbox_status_valid",
        ),
        sa.CheckConstraint(
            "generation > 0",
            name="ck_invitation_email_outbox_generation_valid",
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="ck_invitation_email_outbox_attempts_valid",
        ),
        sa.CheckConstraint(
            "(status = 'sent') = (sent_at IS NOT NULL)",
            name="ck_invitation_email_outbox_sent_at_valid",
        ),
        sa.CheckConstraint(
            "(status = 'processing') = (locked_at IS NOT NULL)",
            name="ck_invitation_email_outbox_locked_at_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_invitation_email_outbox_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invitation_id"],
            ["organization_invitations.tenant_id", "organization_invitations.id"],
            name="fk_invitation_email_outbox_invitation",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_invitation_email_outbox"),
        sa.UniqueConstraint("invitation_id", name="uq_invitation_email_outbox_invitation_id"),
    )
    op.create_index(
        "ix_invitation_email_outbox_status_next_attempt",
        "invitation_email_outbox",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "ix_invitation_email_outbox_tenant_invitation",
        "invitation_email_outbox",
        ["tenant_id", "invitation_id"],
    )

    op.execute("ALTER TABLE invitation_email_outbox ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitation_email_outbox FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON invitation_email_outbox
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )
    op.execute(
        """
        CREATE POLICY email_worker ON invitation_email_outbox
        FOR ALL
        USING (current_setting('app.email_worker', true) = 'on')
        WITH CHECK (current_setting('app.email_worker', true) = 'on')
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS email_worker ON invitation_email_outbox")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON invitation_email_outbox")
    op.drop_index(
        "ix_invitation_email_outbox_tenant_invitation",
        table_name="invitation_email_outbox",
    )
    op.drop_index(
        "ix_invitation_email_outbox_status_next_attempt",
        table_name="invitation_email_outbox",
    )
    op.drop_table("invitation_email_outbox")
    op.drop_constraint(
        "uq_organization_invitations_tenant_id_id",
        "organization_invitations",
        type_="unique",
    )
