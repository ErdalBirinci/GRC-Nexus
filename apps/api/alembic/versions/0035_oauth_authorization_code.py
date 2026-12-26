"""Add interactive OAuth authorization-code consent state for integrations.

Revision ID: 0035_oauth_authorization_code
Revises: 0034_key_rotation
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0035_oauth_authorization_code"
down_revision: str | None = "0034_key_rotation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "integrations",
        sa.Column("oauth_authorized_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "oauth_authorized_requires_credentials",
        "integrations",
        "oauth_authorized_at IS NULL OR credentials_ciphertext IS NOT NULL",
    )

    op.create_table(
        "integration_oauth_states",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("integration_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column("code_verifier_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("code_verifier_nonce", sa.LargeBinary(), nullable=False),
        sa.Column("code_verifier_key_id", sa.String(length=32), nullable=False),
        sa.Column("redirect_uri", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("state_hash ~ '^[0-9a-f]{64}$'", name="state_hash_format"),
        sa.CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        sa.CheckConstraint(
            "consumed_at IS NULL OR consumed_at >= created_at", name="consumed_after_creation"
        ),
        sa.CheckConstraint("length(redirect_uri) > 0", name="redirect_uri_not_blank"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_integration_oauth_states_tenant_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "integration_id"],
            ["integrations.tenant_id", "integrations.id"],
            name="fk_integration_oauth_states_tenant_integration",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_integration_oauth_states_tenant_creator",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_integration_oauth_states_user_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_integration_oauth_states"),
        sa.UniqueConstraint("state_hash", name="uq_integration_oauth_states_state_hash"),
    )
    op.create_index(
        "ix_integration_oauth_states_expires_at",
        "integration_oauth_states",
        ["expires_at"],
    )
    op.create_index(
        "ix_integration_oauth_states_integration",
        "integration_oauth_states",
        ["integration_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_integration_oauth_states_integration", table_name="integration_oauth_states")
    op.drop_index("ix_integration_oauth_states_expires_at", table_name="integration_oauth_states")
    op.drop_table("integration_oauth_states")
    op.drop_constraint("oauth_authorized_requires_credentials", "integrations", type_="check")
    op.drop_column("integrations", "oauth_authorized_at")
