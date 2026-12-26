"""Add durable audit outbox, trigger and shipping lease fields.

Revision ID: 0033_audit_shipping
Revises: 0032_governance_registers
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0033_audit_shipping"
down_revision: str | None = "0032_governance_registers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_outbox",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("audit_event_id", sa.Uuid(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=100), nullable=True),
        sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_object"),
        sa.CheckConstraint(
            "status IN ('pending', 'leased', 'shipped', 'dead_letter')",
            name="status_valid",
        ),
        sa.CheckConstraint("attempts >= 0 AND attempts <= 100", name="attempts_valid"),
        sa.CheckConstraint(
            "(status = 'shipped') = (shipped_at IS NOT NULL)",
            name="shipped_pair_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_audit_outbox_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_outbox"),
        sa.UniqueConstraint(
            "tenant_id", "audit_event_id", name="uq_audit_outbox_tenant_audit_event"
        ),
        sa.UniqueConstraint("audit_event_id", name="uq_audit_outbox_audit_event"),
    )
    op.create_index(
        "ix_audit_outbox_status_available",
        "audit_outbox",
        ["status", "available_at"],
    )
    op.create_index(
        "ix_audit_outbox_tenant_status_available",
        "audit_outbox",
        ["tenant_id", "status", "available_at"],
    )
    op.create_index(
        "ix_audit_outbox_tenant_created",
        "audit_outbox",
        ["tenant_id", "created_at"],
    )

    op.execute("ALTER TABLE audit_outbox ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_outbox FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON audit_outbox
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_events_to_outbox() RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        BEGIN
            IF NEW.tenant_id IS NULL THEN
                RETURN NEW;
            END IF;
            -- Keep the forced tenant policy satisfied inside the definer function.
            PERFORM set_config('app.tenant_id', NEW.tenant_id::text, true);
            INSERT INTO public.audit_outbox (tenant_id, audit_event_id, payload)
            VALUES (
                NEW.tenant_id,
                NEW.id,
                jsonb_build_object(
                    'audit_event_id', NEW.id::text,
                    'tenant_id', NEW.tenant_id::text,
                    'action', NEW.action,
                    'entity_type', NEW.entity_type,
                    'entity_id', NEW.entity_id::text,
                    'actor_user_id', NEW.actor_user_id::text,
                    'actor_membership_id', NEW.actor_membership_id::text,
                    'occurred_at',
                    to_char(
                        NEW.occurred_at AT TIME ZONE 'UTC',
                        'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'
                    ),
                    'request_id', NEW.request_id,
                    'safe_metadata', COALESCE(NEW.safe_metadata, '{}'::jsonb)
                )
            )
            ON CONFLICT (tenant_id, audit_event_id) DO NOTHING;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_events_outbox
        AFTER INSERT ON audit_events
        FOR EACH ROW EXECUTE FUNCTION audit_events_to_outbox()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_events_outbox ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS audit_events_to_outbox()")
    for index_name in (
        "ix_audit_outbox_tenant_created",
        "ix_audit_outbox_tenant_status_available",
        "ix_audit_outbox_status_available",
    ):
        op.drop_index(index_name, table_name="audit_outbox")
    op.drop_table("audit_outbox")
