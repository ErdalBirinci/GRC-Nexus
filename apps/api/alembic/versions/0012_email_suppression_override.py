"""Allow clearing hard bounce suppression while keeping the bounce record.

Revision ID: 0012_email_suppression_override
Revises: 0011_failed_email_addresses
Create Date: 2026-12-25
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012_email_suppression_override"
down_revision: str | None = "0011_failed_email_addresses"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE item record;
        BEGIN
            FOR item IN
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = 'failed_email_addresses'::regclass
                  AND contype = 'c'
                  AND pg_get_constraintdef(oid) LIKE '%suppressed%'
                  AND pg_get_constraintdef(oid) NOT LIKE '%NOT suppressed%'
            LOOP
                EXECUTE format(
                    'ALTER TABLE failed_email_addresses DROP CONSTRAINT %I',
                    item.conname
                );
            END LOOP;
        END $$;
        """
    )
    op.create_check_constraint(
        "suppression_requires_hard_bounce",
        "failed_email_addresses",
        "NOT suppressed OR bounce_type = 'hard'",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE failed_email_addresses SET bounce_type = 'soft' "
        "WHERE suppressed = false AND bounce_type = 'hard'"
    )
    op.execute(
        "ALTER TABLE failed_email_addresses "
        "DROP CONSTRAINT ck_failed_email_addresses_suppression_requires_hard_bounce"
    )
    op.create_check_constraint(
        "suppression_matches_type",
        "failed_email_addresses",
        "suppressed = (bounce_type = 'hard')",
    )
