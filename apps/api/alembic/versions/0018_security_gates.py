"""Add PostgreSQL-backed rate limiting for authentication entry points.

Revision ID: 0018_security_gates
Revises: 0017_reporting
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018_security_gates"
down_revision: str | None = "0017_reporting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "api_rate_limits",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("count >= 0", name="count_valid"),
        sa.PrimaryKeyConstraint("key", name="pk_api_rate_limits"),
    )


def downgrade() -> None:
    op.drop_table("api_rate_limits")
