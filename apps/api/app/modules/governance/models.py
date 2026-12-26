"""AI governance and regulatory intelligence persistence models."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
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

AI_LIFECYCLE_STATUSES = "'proposed', 'development', 'production', 'retired'"
AI_RISK_CLASSIFICATIONS = "'minimal', 'limited', 'high', 'unacceptable'"
AI_SCREENING_OUTCOMES = "'not_required', 'required', 'prohibited'"
REGULATORY_IMPACT_LEVELS = "'low', 'medium', 'high'"
REGULATORY_STATUSES = "'new', 'assessing', 'implemented', 'dismissed'"


class AiSystem(Base):
    __tablename__ = "ai_systems"
    __table_args__ = (
        CheckConstraint("system_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("name <> ''", name="name_not_blank"),
        CheckConstraint("purpose <> ''", name="purpose_not_blank"),
        CheckConstraint("provider <> ''", name="provider_not_blank"),
        CheckConstraint("human_oversight <> ''", name="oversight_not_blank"),
        CheckConstraint("data_categories <> ''", name="data_categories_not_blank"),
        CheckConstraint(
            f"lifecycle_status IN ({AI_LIFECYCLE_STATUSES})", name="lifecycle_status_valid"
        ),
        CheckConstraint(
            f"risk_classification IN ({AI_RISK_CLASSIFICATIONS})",
            name="risk_classification_valid",
        ),
        CheckConstraint(
            f"screening_outcome IN ({AI_SCREENING_OUTCOMES})", name="screening_outcome_valid"
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_ai_systems_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_ai_systems_tenant_owner",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_ai_systems_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "system_code", name="uq_ai_systems_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_ai_systems_tenant_id_id"),
        Index("ix_ai_systems_tenant_status", "tenant_id", "lifecycle_status"),
        Index("ix_ai_systems_tenant_risk", "tenant_id", "risk_classification"),
        Index("ix_ai_systems_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    system_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(200), nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="proposed", server_default="proposed"
    )
    risk_classification: Mapped[str] = mapped_column(
        String(20), nullable=False, default="minimal", server_default="minimal"
    )
    screening_outcome: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_required", server_default="not_required"
    )
    human_oversight: Mapped[str] = mapped_column(Text, nullable=False)
    data_categories: Mapped[str] = mapped_column(Text, nullable=False)
    model_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    next_review_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class RegulatoryUpdate(Base):
    __tablename__ = "regulatory_updates"
    __table_args__ = (
        CheckConstraint("reference_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint("regulator <> ''", name="regulator_not_blank"),
        CheckConstraint("jurisdiction <> ''", name="jurisdiction_not_blank"),
        CheckConstraint("summary <> ''", name="summary_not_blank"),
        CheckConstraint(f"impact_level IN ({REGULATORY_IMPACT_LEVELS})", name="impact_valid"),
        CheckConstraint(f"status IN ({REGULATORY_STATUSES})", name="status_valid"),
        CheckConstraint(
            "effective_at IS NULL OR published_at IS NULL OR effective_at >= published_at",
            name="dates_ordered",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_regulatory_updates_tenant_id",
        ),
        ForeignKeyConstraint(
            ["affected_framework_id"],
            ["frameworks.id"],
            ondelete="RESTRICT",
            name="fk_regulatory_updates_framework",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_regulatory_updates_tenant_owner",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_regulatory_updates_tenant_creator",
        ),
        UniqueConstraint("tenant_id", "reference_code", name="uq_regulatory_updates_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_regulatory_updates_tenant_id_id"),
        Index("ix_regulatory_updates_tenant_status", "tenant_id", "status"),
        Index("ix_regulatory_updates_tenant_impact", "tenant_id", "impact_level"),
        Index("ix_regulatory_updates_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reference_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    regulator: Mapped[str] = mapped_column(String(200), nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(120), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    impact_level: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium", server_default="medium"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="new", server_default="new"
    )
    impact_assessment: Mapped[str | None] = mapped_column(Text, nullable=True)
    affected_framework_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
