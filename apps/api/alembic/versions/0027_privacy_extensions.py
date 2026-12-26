"""Extend Privacy Operations with breach, transfer and consent registers.

Revision ID: 0027_privacy_extensions
Revises: 0026_automation_engine
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0027_privacy_extensions"
down_revision: str | None = "0026_automation_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RISK_RATINGS = "'low', 'medium', 'high', 'critical'"
_BREACH_STATUSES = "'identified', 'assessing', 'notified', 'closed'"
_TRANSFER_MECHANISMS = "'adequacy', 'scc', 'bcr', 'derogation', 'other'"
_TRANSFER_STATUSES = "'draft', 'active', 'suspended', 'retired'"
_CONSENT_LAWFUL_BASES = "'consent', 'legitimate_interests'"
_CONSENT_STATUSES = "'active', 'withdrawn', 'expired'"


def upgrade() -> None:
    op.create_table(
        "privacy_breaches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("breach_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("risk_level", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="identified", nullable=False),
        sa.Column(
            "supervisory_notification_required",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column("supervisory_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notification_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("individuals_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("affected_data_categories", sa.Text(), nullable=False),
        sa.Column("affected_individuals_estimate", sa.Integer(), nullable=True),
        sa.Column("root_cause", sa.Text(), nullable=True),
        sa.Column("remediation_summary", sa.Text(), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("breach_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        sa.CheckConstraint("title <> ''", name="title_not_blank"),
        sa.CheckConstraint("description <> ''", name="description_not_blank"),
        sa.CheckConstraint("affected_data_categories <> ''", name="affected_data_not_blank"),
        sa.CheckConstraint(f"risk_level IN ({_RISK_RATINGS})", name="risk_level_valid"),
        sa.CheckConstraint(f"status IN ({_BREACH_STATUSES})", name="status_valid"),
        sa.CheckConstraint(
            "affected_individuals_estimate IS NULL OR affected_individuals_estimate >= 0",
            name="affected_individuals_non_negative",
        ),
        sa.CheckConstraint(
            "occurred_at IS NULL OR occurred_at <= discovered_at",
            name="occurred_before_discovered",
        ),
        sa.CheckConstraint(
            "notification_due_at IS NULL OR notification_due_at >= discovered_at",
            name="notification_due_after_discovered",
        ),
        sa.CheckConstraint(
            "supervisory_notified_at IS NULL OR supervisory_notification_required",
            name="supervisory_notice_requires_required_flag",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_privacy_breaches_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_privacy_breaches_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_privacy_breaches_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_privacy_breaches"),
        sa.UniqueConstraint("tenant_id", "breach_code", name="uq_privacy_breaches_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_privacy_breaches_tenant_id_id"),
    )
    op.create_index(
        "ix_privacy_breaches_tenant_status", "privacy_breaches", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_privacy_breaches_tenant_discovered",
        "privacy_breaches",
        ["tenant_id", "discovered_at"],
    )
    op.create_index(
        "ix_privacy_breaches_tenant_owner", "privacy_breaches", ["tenant_id", "owner_membership_id"]
    )
    op.create_index(
        "ix_privacy_breaches_tenant_creator",
        "privacy_breaches",
        ["tenant_id", "created_by_membership_id"],
    )

    op.create_table(
        "privacy_transfers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("transfer_code", sa.String(length=64), nullable=False),
        sa.Column("recipient_name", sa.String(length=200), nullable=False),
        sa.Column("recipient_country", sa.String(length=100), nullable=False),
        sa.Column("mechanism", sa.String(length=16), nullable=False),
        sa.Column("tia_summary", sa.Text(), nullable=True),
        sa.Column("safeguard_reference", sa.String(length=500), nullable=True),
        sa.Column("processing_activity_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="draft", nullable=False),
        sa.Column("review_at", sa.Date(), nullable=True),
        sa.Column("owner_membership_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "transfer_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"
        ),
        sa.CheckConstraint("recipient_name <> ''", name="recipient_not_blank"),
        sa.CheckConstraint("recipient_country <> ''", name="recipient_country_not_blank"),
        sa.CheckConstraint(f"mechanism IN ({_TRANSFER_MECHANISMS})", name="mechanism_valid"),
        sa.CheckConstraint(f"status IN ({_TRANSFER_STATUSES})", name="status_valid"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_privacy_transfers_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            name="fk_privacy_transfers_tenant_activity",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_privacy_transfers_tenant_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_privacy_transfers_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_privacy_transfers"),
        sa.UniqueConstraint("tenant_id", "transfer_code", name="uq_privacy_transfers_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_privacy_transfers_tenant_id_id"),
    )
    op.create_index(
        "ix_privacy_transfers_tenant_status", "privacy_transfers", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_privacy_transfers_tenant_activity",
        "privacy_transfers",
        ["tenant_id", "processing_activity_id"],
    )
    op.create_index(
        "ix_privacy_transfers_tenant_review", "privacy_transfers", ["tenant_id", "review_at"]
    )
    op.create_index(
        "ix_privacy_transfers_tenant_owner",
        "privacy_transfers",
        ["tenant_id", "owner_membership_id"],
    )
    op.create_index(
        "ix_privacy_transfers_tenant_creator",
        "privacy_transfers",
        ["tenant_id", "created_by_membership_id"],
    )

    op.create_table(
        "privacy_consents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("consent_code", sa.String(length=64), nullable=False),
        sa.Column("subject_reference", sa.String(length=120), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("lawful_basis", sa.String(length=32), nullable=False),
        sa.Column("processing_activity_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("granted_at", sa.Date(), nullable=False),
        sa.Column("withdrawn_at", sa.Date(), nullable=True),
        sa.Column("expires_at", sa.Date(), nullable=True),
        sa.Column("evidence_reference", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "consent_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"
        ),
        sa.CheckConstraint("subject_reference <> ''", name="subject_reference_not_blank"),
        sa.CheckConstraint("purpose <> ''", name="purpose_not_blank"),
        sa.CheckConstraint(f"lawful_basis IN ({_CONSENT_LAWFUL_BASES})", name="lawful_basis_valid"),
        sa.CheckConstraint(f"status IN ({_CONSENT_STATUSES})", name="status_valid"),
        sa.CheckConstraint(
            "withdrawn_at IS NULL OR withdrawn_at >= granted_at",
            name="withdrawn_not_before_granted",
        ),
        sa.CheckConstraint(
            "expires_at IS NULL OR expires_at >= granted_at",
            name="expires_not_before_granted",
        ),
        sa.CheckConstraint(
            "status <> 'withdrawn' OR withdrawn_at IS NOT NULL",
            name="withdrawal_date_required",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_privacy_consents_tenant_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            name="fk_privacy_consents_tenant_activity",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_privacy_consents_tenant_creator",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_privacy_consents"),
        sa.UniqueConstraint("tenant_id", "consent_code", name="uq_privacy_consents_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_privacy_consents_tenant_id_id"),
    )
    op.create_index(
        "ix_privacy_consents_tenant_status", "privacy_consents", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_privacy_consents_tenant_activity",
        "privacy_consents",
        ["tenant_id", "processing_activity_id"],
    )
    op.create_index(
        "ix_privacy_consents_tenant_created",
        "privacy_consents",
        ["tenant_id", "created_by_membership_id"],
    )

    for table in ("privacy_breaches", "privacy_transfers", "privacy_consents"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )


def downgrade() -> None:
    for table in ("privacy_consents", "privacy_transfers", "privacy_breaches"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")

    for index_name in (
        "ix_privacy_consents_tenant_created",
        "ix_privacy_consents_tenant_activity",
        "ix_privacy_consents_tenant_status",
    ):
        op.drop_index(index_name, table_name="privacy_consents")
    op.drop_table("privacy_consents")

    for index_name in (
        "ix_privacy_transfers_tenant_creator",
        "ix_privacy_transfers_tenant_owner",
        "ix_privacy_transfers_tenant_review",
        "ix_privacy_transfers_tenant_activity",
        "ix_privacy_transfers_tenant_status",
    ):
        op.drop_index(index_name, table_name="privacy_transfers")
    op.drop_table("privacy_transfers")

    for index_name in (
        "ix_privacy_breaches_tenant_creator",
        "ix_privacy_breaches_tenant_owner",
        "ix_privacy_breaches_tenant_discovered",
        "ix_privacy_breaches_tenant_status",
    ):
        op.drop_index(index_name, table_name="privacy_breaches")
    op.drop_table("privacy_breaches")
