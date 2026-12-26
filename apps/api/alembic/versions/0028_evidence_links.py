"""Add evidence links to risks, vendors, processing activities and audits.

Revision ID: 0028_evidence_links
Revises: 0027_privacy_extensions
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0028_evidence_links"
down_revision: str | None = "0027_privacy_extensions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "evidence_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("linked_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "entity_type IN ('risk', 'vendor', 'processing_activity', 'audit')",
            name="entity_type_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_evidence_links_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "evidence_id"],
            ["evidence_items.tenant_id", "evidence_items.id"],
            name="fk_evidence_links_tenant_evidence",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "linked_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_evidence_links_tenant_linked_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_evidence_links"),
        sa.UniqueConstraint(
            "tenant_id",
            "evidence_id",
            "entity_type",
            "entity_id",
            name="uq_evidence_links_target",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_evidence_links_tenant_id_id"),
    )
    op.create_index(
        "ix_evidence_links_tenant_evidence", "evidence_links", ["tenant_id", "evidence_id"]
    )
    op.create_index(
        "ix_evidence_links_tenant_entity",
        "evidence_links",
        ["tenant_id", "entity_type", "entity_id"],
    )
    op.execute("ALTER TABLE evidence_links ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE evidence_links FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON evidence_links
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON evidence_links")
    op.drop_index("ix_evidence_links_tenant_entity", table_name="evidence_links")
    op.drop_index("ix_evidence_links_tenant_evidence", table_name="evidence_links")
    op.drop_table("evidence_links")
