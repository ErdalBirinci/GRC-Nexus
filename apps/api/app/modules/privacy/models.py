"""Privacy operations persistence models (RoPA, DPIA and data subject requests)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base

LAWFUL_BASES = (
    "'consent', 'contract', 'legal_obligation', 'vital_interests', "
    "'public_task', 'legitimate_interests'"
)
CONTROLLER_ROLES = "'controller', 'joint_controller', 'processor'"
ACTIVITY_STATUSES = "'draft', 'active', 'under_review', 'retired'"
DPIA_STATUSES = "'screening', 'in_progress', 'pending_dpo', 'approved', 'rejected'"
DPIA_SCREENINGS = "'not_required', 'required', 'prior_consultation'"
RISK_RATINGS = "'low', 'medium', 'high', 'critical'"
DSR_TYPES = (
    "'access', 'rectification', 'erasure', 'restriction', 'portability', "
    "'objection', 'automated_decision'"
)
DSR_STATUSES = (
    "'received', 'identity_verification', 'in_progress', 'awaiting_processor', "
    "'completed', 'rejected', 'withdrawn'"
)
BREACH_STATUSES = "'identified', 'assessing', 'notified', 'closed'"
TRANSFER_MECHANISMS = "'adequacy', 'scc', 'bcr', 'derogation', 'other'"
TRANSFER_STATUSES = "'draft', 'active', 'suspended', 'retired'"
CONSENT_LAWFUL_BASES = "'consent', 'legitimate_interests'"
CONSENT_STATUSES = "'active', 'withdrawn', 'expired'"
_CODE_CHECK = "code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'"


class ProcessingActivity(Base):
    __tablename__ = "processing_activities"
    __table_args__ = (
        CheckConstraint("activity_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("name <> ''", name="name_not_blank"),
        CheckConstraint("purpose <> ''", name="purpose_not_blank"),
        CheckConstraint("data_subject_categories <> ''", name="data_subjects_not_blank"),
        CheckConstraint("personal_data_categories <> ''", name="personal_data_not_blank"),
        CheckConstraint("retention_period <> ''", name="retention_not_blank"),
        CheckConstraint(f"lawful_basis IN ({LAWFUL_BASES})", name="lawful_basis_valid"),
        CheckConstraint(f"controller_role IN ({CONTROLLER_ROLES})", name="controller_role_valid"),
        CheckConstraint(f"status IN ({ACTIVITY_STATUSES})", name="status_valid"),
        CheckConstraint(
            "next_review_at IS NULL OR last_reviewed_at IS NULL "
            "OR next_review_at >= last_reviewed_at",
            name="review_dates_ordered",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_processing_activities_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            ondelete="RESTRICT",
            name="fk_processing_activities_tenant_vendor",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_processing_activities_tenant_owner",
        ),
        UniqueConstraint("tenant_id", "activity_code", name="uq_processing_activities_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_processing_activities_tenant_id_id"),
        Index("ix_processing_activities_tenant_status", "tenant_id", "status"),
        Index("ix_processing_activities_tenant_vendor", "tenant_id", "vendor_id"),
        Index("ix_processing_activities_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    activity_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    lawful_basis: Mapped[str] = mapped_column(String(32), nullable=False)
    controller_role: Mapped[str] = mapped_column(
        String(24), nullable=False, default="controller", server_default="controller"
    )
    special_category_data: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    data_subject_categories: Mapped[str] = mapped_column(Text, nullable=False)
    personal_data_categories: Mapped[str] = mapped_column(Text, nullable=False)
    systems: Mapped[str | None] = mapped_column(Text, nullable=True)
    retention_period: Mapped[str] = mapped_column(String(200), nullable=False)
    transfer_mechanism: Mapped[str | None] = mapped_column(String(200), nullable=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft"
    )
    last_reviewed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    next_review_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Dpia(Base):
    __tablename__ = "dpias"
    __table_args__ = (
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint("necessity_assessment <> ''", name="necessity_not_blank"),
        CheckConstraint("risk_description <> ''", name="risk_not_blank"),
        CheckConstraint(f"status IN ({DPIA_STATUSES})", name="status_valid"),
        CheckConstraint(f"screening_outcome IN ({DPIA_SCREENINGS})", name="screening_valid"),
        CheckConstraint(f"risk_rating IN ({RISK_RATINGS})", name="risk_rating_valid"),
        CheckConstraint(
            f"residual_risk_rating IS NULL OR residual_risk_rating IN ({RISK_RATINGS})",
            name="residual_rating_valid",
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'rejected') OR "
            "(dpo_opinion IS NOT NULL AND btrim(dpo_opinion) <> '')",
            name="dpo_opinion_required_for_decision",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_dpias_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            ondelete="CASCADE",
            name="fk_dpias_tenant_activity",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_dpias_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_dpias_tenant_id_id"),
        Index("ix_dpias_tenant_activity", "tenant_id", "processing_activity_id"),
        Index("ix_dpias_tenant_status", "tenant_id", "status"),
        Index("ix_dpias_tenant_creator", "tenant_id", "created_by_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    processing_activity_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="screening", server_default="screening"
    )
    screening_outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    risk_rating: Mapped[str] = mapped_column(String(20), nullable=False)
    necessity_assessment: Mapped[str] = mapped_column(Text, nullable=False)
    risk_description: Mapped[str] = mapped_column(Text, nullable=False)
    mitigation_measures: Mapped[str | None] = mapped_column(Text, nullable=True)
    residual_risk_rating: Mapped[str | None] = mapped_column(String(20), nullable=True)
    dpo_opinion: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_review_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class DataSubjectRequest(Base):
    __tablename__ = "data_subject_requests"
    __table_args__ = (
        CheckConstraint("request_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("requester_name <> ''", name="requester_not_blank"),
        CheckConstraint(f"request_type IN ({DSR_TYPES})", name="request_type_valid"),
        CheckConstraint(f"status IN ({DSR_STATUSES})", name="status_valid"),
        CheckConstraint("due_at >= received_at", name="due_after_received"),
        CheckConstraint(
            "(status IN ('completed', 'rejected', 'withdrawn')) = (completed_at IS NOT NULL)",
            name="completed_pair_valid",
        ),
        CheckConstraint(
            "status <> 'completed' OR "
            "(resolution_summary IS NOT NULL AND btrim(resolution_summary) <> '')",
            name="resolution_required_for_completion",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_data_subject_requests_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            ondelete="RESTRICT",
            name="fk_data_subject_requests_tenant_activity",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_data_subject_requests_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "request_code", name="uq_data_subject_requests_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_data_subject_requests_tenant_id_id"),
        Index("ix_data_subject_requests_tenant_status", "tenant_id", "status"),
        Index("ix_data_subject_requests_tenant_due", "tenant_id", "due_at"),
        Index("ix_data_subject_requests_tenant_activity", "tenant_id", "processing_activity_id"),
        Index("ix_data_subject_requests_tenant_creator", "tenant_id", "created_by_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    request_code: Mapped[str] = mapped_column(String(64), nullable=False)
    request_type: Mapped[str] = mapped_column(String(32), nullable=False)
    requester_name: Mapped[str] = mapped_column(String(200), nullable=False)
    identity_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    received_at: Mapped[date] = mapped_column(Date, nullable=False)
    due_at: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="received", server_default="received"
    )
    processing_activity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    resolution_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PrivacyBreach(Base):
    __tablename__ = "privacy_breaches"
    __table_args__ = (
        CheckConstraint("breach_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint("description <> ''", name="description_not_blank"),
        CheckConstraint("affected_data_categories <> ''", name="affected_data_not_blank"),
        CheckConstraint(f"risk_level IN ({RISK_RATINGS})", name="risk_level_valid"),
        CheckConstraint(f"status IN ({BREACH_STATUSES})", name="status_valid"),
        CheckConstraint(
            "affected_individuals_estimate IS NULL OR affected_individuals_estimate >= 0",
            name="affected_individuals_non_negative",
        ),
        CheckConstraint(
            "occurred_at IS NULL OR occurred_at <= discovered_at",
            name="occurred_before_discovered",
        ),
        CheckConstraint(
            "notification_due_at IS NULL OR notification_due_at >= discovered_at",
            name="notification_due_after_discovered",
        ),
        CheckConstraint(
            "supervisory_notified_at IS NULL OR supervisory_notification_required",
            name="supervisory_notice_requires_required_flag",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_privacy_breaches_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_privacy_breaches_tenant_owner",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_privacy_breaches_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "breach_code", name="uq_privacy_breaches_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_privacy_breaches_tenant_id_id"),
        Index("ix_privacy_breaches_tenant_status", "tenant_id", "status"),
        Index("ix_privacy_breaches_tenant_discovered", "tenant_id", "discovered_at"),
        Index("ix_privacy_breaches_tenant_owner", "tenant_id", "owner_membership_id"),
        Index("ix_privacy_breaches_tenant_creator", "tenant_id", "created_by_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    breach_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="identified", server_default="identified"
    )
    supervisory_notification_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    supervisory_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notification_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    individuals_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    affected_data_categories: Mapped[str] = mapped_column(Text, nullable=False)
    affected_individuals_estimate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    remediation_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PrivacyTransfer(Base):
    __tablename__ = "privacy_transfers"
    __table_args__ = (
        CheckConstraint("transfer_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("recipient_name <> ''", name="recipient_not_blank"),
        CheckConstraint("recipient_country <> ''", name="recipient_country_not_blank"),
        CheckConstraint(f"mechanism IN ({TRANSFER_MECHANISMS})", name="mechanism_valid"),
        CheckConstraint(f"status IN ({TRANSFER_STATUSES})", name="status_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_privacy_transfers_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            ondelete="RESTRICT",
            name="fk_privacy_transfers_tenant_activity",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_privacy_transfers_tenant_owner",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_privacy_transfers_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "transfer_code", name="uq_privacy_transfers_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_privacy_transfers_tenant_id_id"),
        Index("ix_privacy_transfers_tenant_status", "tenant_id", "status"),
        Index("ix_privacy_transfers_tenant_activity", "tenant_id", "processing_activity_id"),
        Index("ix_privacy_transfers_tenant_review", "tenant_id", "review_at"),
        Index("ix_privacy_transfers_tenant_owner", "tenant_id", "owner_membership_id"),
        Index("ix_privacy_transfers_tenant_creator", "tenant_id", "created_by_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    transfer_code: Mapped[str] = mapped_column(String(64), nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(200), nullable=False)
    recipient_country: Mapped[str] = mapped_column(String(100), nullable=False)
    mechanism: Mapped[str] = mapped_column(String(16), nullable=False)
    tia_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    safeguard_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    processing_activity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="draft", server_default="draft"
    )
    review_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PrivacyConsent(Base):
    __tablename__ = "privacy_consents"
    __table_args__ = (
        CheckConstraint("consent_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("subject_reference <> ''", name="subject_reference_not_blank"),
        CheckConstraint("purpose <> ''", name="purpose_not_blank"),
        CheckConstraint(f"lawful_basis IN ({CONSENT_LAWFUL_BASES})", name="lawful_basis_valid"),
        CheckConstraint(f"status IN ({CONSENT_STATUSES})", name="status_valid"),
        CheckConstraint(
            "withdrawn_at IS NULL OR withdrawn_at >= granted_at",
            name="withdrawn_not_before_granted",
        ),
        CheckConstraint(
            "expires_at IS NULL OR expires_at >= granted_at",
            name="expires_not_before_granted",
        ),
        CheckConstraint(
            "status <> 'withdrawn' OR withdrawn_at IS NOT NULL",
            name="withdrawal_date_required",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_privacy_consents_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "processing_activity_id"],
            ["processing_activities.tenant_id", "processing_activities.id"],
            ondelete="RESTRICT",
            name="fk_privacy_consents_tenant_activity",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_privacy_consents_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "consent_code", name="uq_privacy_consents_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_privacy_consents_tenant_id_id"),
        Index("ix_privacy_consents_tenant_status", "tenant_id", "status"),
        Index("ix_privacy_consents_tenant_activity", "tenant_id", "processing_activity_id"),
        Index("ix_privacy_consents_tenant_created", "tenant_id", "created_by_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    consent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    lawful_basis: Mapped[str] = mapped_column(String(32), nullable=False)
    processing_activity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    granted_at: Mapped[date] = mapped_column(Date, nullable=False)
    withdrawn_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
