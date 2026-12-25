"""Add tenant-scoped failed email addresses and bounce suppression.

Revision ID: 0011_failed_email_addresses
Revises: 0010_application_metrics
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_failed_email_addresses"
down_revision: str | None = "0010_application_metrics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "failed_email_addresses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("bounce_type", sa.String(length=10), server_default="soft", nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("bounce_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("suppressed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "first_bounced_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_bounced_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "bounce_type IN ('hard', 'soft')",
            name="bounce_type_valid",
        ),
        sa.CheckConstraint(
            "bounce_count >= 1",
            name="bounce_count_valid",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR reason_code ~ '^[a-z0-9][a-z0-9_.-]{0,63}$'",
            name="reason_code_valid",
        ),
        sa.CheckConstraint(
            "suppressed = (bounce_type = 'hard')",
            name="suppression_matches_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_failed_email_addresses_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_failed_email_addresses"),
        sa.UniqueConstraint(
            "tenant_id",
            "email",
            name="uq_failed_email_addresses_tenant_email",
        ),
    )
    op.create_index(
        "ix_failed_email_addresses_tenant_last_bounced",
        "failed_email_addresses",
        ["tenant_id", "last_bounced_at"],
    )
    op.execute("ALTER TABLE failed_email_addresses ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE failed_email_addresses FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON failed_email_addresses
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON failed_email_addresses")
    op.drop_index(
        "ix_failed_email_addresses_tenant_last_bounced",
        table_name="failed_email_addresses",
    )
    op.drop_table("failed_email_addresses")
