"""Add audit plan approval workflow and control/requirement evidence links.

Revision ID: 0036_audit_approval_links
Revises: 0035_oauth_authorization_code
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0036_audit_approval_links"
down_revision: str | None = "0035_oauth_authorization_code"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("entity_type_valid", "evidence_links", type_="check")
    op.create_check_constraint(
        "entity_type_valid",
        "evidence_links",
        "entity_type IN ('risk', 'vendor', 'processing_activity', 'audit', 'control', "
        "'requirement')",
    )

    op.add_column(
        "audits",
        sa.Column(
            "approval_status", sa.String(length=20), server_default="pending", nullable=False
        ),
    )
    op.add_column("audits", sa.Column("approval_note", sa.Text(), nullable=True))
    op.add_column("audits", sa.Column("approved_by_membership_id", sa.Uuid(), nullable=True))
    op.add_column("audits", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    # Audits recorded before this migration were not gated by approval. Keep them usable.
    op.execute(
        "UPDATE audits SET approval_status = 'approved', "
        "approved_by_membership_id = lead_auditor_membership_id, approved_at = updated_at"
    )
    op.create_check_constraint(
        "approval_status_valid",
        "audits",
        "approval_status IN ('pending', 'approved', 'rejected')",
    )
    op.create_check_constraint(
        "approval_decision_pair_valid",
        "audits",
        "(approval_status IN ('approved', 'rejected')) = (approved_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "approval_approver_pair_valid",
        "audits",
        "(approved_at IS NULL) = (approved_by_membership_id IS NULL)",
    )
    op.create_check_constraint(
        "approval_pending_note_valid",
        "audits",
        "approval_status <> 'pending' OR approval_note IS NULL",
    )
    op.create_check_constraint(
        "approval_rejection_note_required",
        "audits",
        "approval_status <> 'rejected' OR "
        "(approval_note IS NOT NULL AND btrim(approval_note) <> '')",
    )
    op.create_foreign_key(
        "fk_audits_tenant_approved_by",
        "audits",
        "organization_memberships",
        ["tenant_id", "approved_by_membership_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_audits_tenant_approval", "audits", ["tenant_id", "approval_status"])


def downgrade() -> None:
    op.drop_index("ix_audits_tenant_approval", table_name="audits")
    op.drop_constraint("fk_audits_tenant_approved_by", "audits", type_="foreignkey")
    op.drop_constraint("approval_rejection_note_required", "audits", type_="check")
    op.drop_constraint("approval_pending_note_valid", "audits", type_="check")
    op.drop_constraint("approval_approver_pair_valid", "audits", type_="check")
    op.drop_constraint("approval_decision_pair_valid", "audits", type_="check")
    op.drop_constraint("approval_status_valid", "audits", type_="check")
    op.drop_column("audits", "approved_at")
    op.drop_column("audits", "approved_by_membership_id")
    op.drop_column("audits", "approval_note")
    op.drop_column("audits", "approval_status")

    op.execute("DELETE FROM evidence_links WHERE entity_type IN ('control', 'requirement')")
    op.drop_constraint("entity_type_valid", "evidence_links", type_="check")
    op.create_check_constraint(
        "entity_type_valid",
        "evidence_links",
        "entity_type IN ('risk', 'vendor', 'processing_activity', 'audit')",
    )
