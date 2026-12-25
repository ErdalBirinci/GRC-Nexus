"""Add invitation email rate limits and resend cooldown.

Revision ID: 0009_invitation_rate_limits
Revises: 0008_invitation_email_outbox
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_invitation_rate_limits"
down_revision: str | None = "0008_invitation_email_outbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "invitation_email_outbox",
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "invitation_email_rate_limits",
        sa.Column("recipient_hash", sa.String(length=64), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("send_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "send_count >= 0",
            name="ck_invitation_email_rate_limits_send_count_valid",
        ),
        sa.PrimaryKeyConstraint("recipient_hash", name="pk_invitation_email_rate_limits"),
    )


def downgrade() -> None:
    op.drop_table("invitation_email_rate_limits")
    op.drop_column("invitation_email_outbox", "requested_at")
