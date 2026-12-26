"""Add credential key identifiers for integration key rotation.

Revision ID: 0034_key_rotation
Revises: 0033_audit_shipping
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0034_key_rotation"
down_revision: str | None = "0033_audit_shipping"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "integrations",
        sa.Column("credentials_key_id", sa.String(length=32), nullable=True),
    )
    op.execute(
        "UPDATE integrations SET credentials_key_id = 'v1' WHERE credentials_ciphertext IS NOT NULL"
    )
    op.create_check_constraint(
        "credentials_key_pair_valid",
        "integrations",
        "(credentials_ciphertext IS NULL) = (credentials_key_id IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("credentials_key_pair_valid", "integrations", type_="check")
    op.drop_column("integrations", "credentials_key_id")
