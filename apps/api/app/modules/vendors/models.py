"""Vendor risk register and assessment models."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base

VENDOR_CATEGORIES = "'software', 'cloud', 'services', 'infrastructure', 'other'"
VENDOR_CRITICALITIES = "'low', 'medium', 'high', 'critical'"
VENDOR_STATUSES = "'active', 'inactive', 'under_review', 'terminated'"
ASSESSMENT_RATINGS = "'low', 'medium', 'high', 'critical'"
ASSESSMENT_STATUSES = "'planned', 'in_progress', 'completed'"
QUESTIONNAIRE_STATUSES = "'draft', 'sent', 'completed'"
QUESTIONNAIRE_ANSWERS = "'yes', 'partial', 'no', 'not_applicable'"


class Vendor(Base):
    __tablename__ = "vendors"
    __table_args__ = (
        CheckConstraint("vendor_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("name <> ''", name="name_not_blank"),
        CheckConstraint(f"category IN ({VENDOR_CATEGORIES})", name="category_valid"),
        CheckConstraint(f"criticality IN ({VENDOR_CRITICALITIES})", name="criticality_valid"),
        CheckConstraint(f"status IN ({VENDOR_STATUSES})", name="status_valid"),
        CheckConstraint(
            "contact_email IS NULL OR "
            "contact_email ~ '^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$'",
            name="contact_email_format",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_vendors_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_vendors_tenant_owner",
        ),
        UniqueConstraint("tenant_id", "vendor_code", name="uq_vendors_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_vendors_tenant_id_id"),
        Index("ix_vendors_tenant_status", "tenant_id", "status"),
        Index("ix_vendors_tenant_criticality", "tenant_id", "criticality"),
        Index("ix_vendors_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    vendor_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(
        String(24), nullable=False, default="other", server_default="other"
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    criticality: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium"
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="active", server_default="active"
    )
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(60), nullable=True)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    next_review_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class VendorAssessment(Base):
    __tablename__ = "vendor_assessments"
    __table_args__ = (
        CheckConstraint(f"risk_rating IN ({ASSESSMENT_RATINGS})", name="risk_rating_valid"),
        CheckConstraint(f"status IN ({ASSESSMENT_STATUSES})", name="status_valid"),
        CheckConstraint("summary <> ''", name="summary_not_blank"),
        CheckConstraint(
            "next_review_at IS NULL OR next_review_at >= assessment_date",
            name="next_review_after_assessment",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_vendor_assessments_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            ondelete="CASCADE",
            name="fk_vendor_assessments_tenant_vendor",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "assessed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_vendor_assessments_tenant_assessor",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_vendor_assessments_tenant_id_id"),
        Index("ix_vendor_assessments_tenant_vendor", "tenant_id", "vendor_id"),
        Index("ix_vendor_assessments_vendor_id", "vendor_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    assessment_date: Mapped[date] = mapped_column(Date, nullable=False)
    risk_rating: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="completed", server_default="completed"
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    assessed_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    next_review_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class VendorQuestionnaire(Base):
    __tablename__ = "vendor_questionnaires"
    __table_args__ = (
        CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        CheckConstraint(f"status IN ({QUESTIONNAIRE_STATUSES})", name="status_valid"),
        CheckConstraint(
            f"risk_rating IS NULL OR risk_rating IN ({ASSESSMENT_RATINGS})",
            name="risk_rating_valid",
        ),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
        CheckConstraint("(status = 'draft') = (sent_at IS NULL)", name="draft_not_sent"),
        CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name="completed_timestamp_valid",
        ),
        CheckConstraint(
            "(completed_at IS NULL) = (score IS NULL)", name="score_matches_completion"
        ),
        CheckConstraint(
            "(completed_at IS NULL) = (risk_rating IS NULL)",
            name="rating_matches_completion",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= sent_at", name="completion_after_send"
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_vendor_questionnaires_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["vendors.tenant_id", "vendors.id"],
            ondelete="CASCADE",
            name="fk_vendor_questionnaires_tenant_vendor",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_vendor_questionnaires_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_vendor_questionnaires_tenant_id_id"),
        Index("ix_vendor_questionnaires_tenant_vendor", "tenant_id", "vendor_id"),
        Index("ix_vendor_questionnaires_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="draft", server_default="draft"
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_rating: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class VendorQuestionnaireAnswer(Base):
    __tablename__ = "vendor_questionnaire_answers"
    __table_args__ = (
        CheckConstraint("btrim(question_text) <> ''", name="question_text_not_blank"),
        CheckConstraint(f"answer IN ({QUESTIONNAIRE_ANSWERS})", name="answer_valid"),
        CheckConstraint(
            "(answer = 'not_applicable') = (score IS NULL)", name="score_matches_answer"
        ),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 2)", name="score_range"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_vendor_questionnaire_answers_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "questionnaire_id"],
            ["vendor_questionnaires.tenant_id", "vendor_questionnaires.id"],
            ondelete="CASCADE",
            name="fk_vendor_questionnaire_answers_tenant_questionnaire",
        ),
        UniqueConstraint(
            "tenant_id",
            "questionnaire_id",
            "question_code",
            name="uq_vendor_questionnaire_answers_question",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_vendor_questionnaire_answers_tenant_id_id"),
        Index(
            "ix_vendor_questionnaire_answers_tenant_questionnaire",
            "tenant_id",
            "questionnaire_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    questionnaire_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    question_code: Mapped[str] = mapped_column(String(32), nullable=False)
    question_text: Mapped[str] = mapped_column(String(500), nullable=False)
    answer: Mapped[str] = mapped_column(String(20), nullable=False)
    score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
