"""Add durable aggregate operational metrics.

Revision ID: 0010_application_metrics
Revises: 0009_invitation_rate_limits
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_application_metrics"
down_revision: str | None = "0009_invitation_rate_limits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Global aggregate counters only; rows contain no tenant, recipient or token data.
    op.create_table(
        "application_metrics",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("value", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("value >= 0", name="ck_application_metrics_value_valid"),
        sa.PrimaryKeyConstraint("name", name="pk_application_metrics"),
    )


def downgrade() -> None:
    op.drop_table("application_metrics")
