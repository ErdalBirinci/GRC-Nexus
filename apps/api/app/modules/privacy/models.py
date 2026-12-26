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
