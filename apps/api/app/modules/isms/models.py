"""Phase 2 ISMS models: frameworks, requirements, controls, mappings and SoA."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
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

CONTROL_STATUS_CHECK = (
    "implementation_status IN ('not_assessed', 'planned', 'in_progress', 'implemented', "
    "'not_applicable', 'needs_improvement')"
)


class Framework(Base):
    __tablename__ = "frameworks"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'draft', 'retired')", name="status_valid"),
        CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from",
            name="effective_dates_valid",
        ),
        UniqueConstraint("tenant_id", "code", name="uq_frameworks_tenant_code"),
        Index("ix_frameworks_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_frameworks_tenant_id"),
        nullable=True,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    jurisdiction: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    license_notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default="active"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'draft', 'retired')", name="status_valid"),
        CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from",
            name="effective_dates_valid",
        ),
        UniqueConstraint("framework_id", "requirement_code", name="uq_requirements_framework_code"),
        Index("ix_requirements_framework_id", "framework_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_requirements_tenant_id"),
        nullable=True,
    )
    framework_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("frameworks.id", ondelete="RESTRICT", name="fk_requirements_framework_id"),
        nullable=False,
    )
    requirement_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description_or_summary: Mapped[str] = mapped_column(Text, nullable=False)
    source_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    applicability_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default="active"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Control(Base):
    __tablename__ = "controls"
    __table_args__ = (
        CheckConstraint("control_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint(CONTROL_STATUS_CHECK, name="status_valid"),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_controls_tenant_owner",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "control_code", name="uq_controls_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_controls_tenant_id_id"),
        Index("ix_controls_tenant_status", "tenant_id", "implementation_status"),
        Index("ix_controls_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_controls_tenant_id"),
        nullable=False,
    )
    control_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    control_domain: Mapped[str | None] = mapped_column(String(120), nullable=True)
    control_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    implementation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="not_assessed", server_default="not_assessed"
    )
    review_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ControlRequirementMapping(Base):
    __tablename__ = "control_requirement_mappings"
    __table_args__ = (
        CheckConstraint("mapping_type IN ('direct', 'partial', 'supporting')", name="type_valid"),
        CheckConstraint("confidence IN ('high', 'medium', 'low')", name="confidence_valid"),
        CheckConstraint(
            "review_status IN ('unreviewed', 'reviewed', 'rejected')", name="review_valid"
        ),
        CheckConstraint(
            "(review_status = 'unreviewed') = (reviewed_by_membership_id IS NULL)",
            name="reviewer_pair",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_control_requirement_mappings_tenant_control",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reviewed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_control_requirement_mappings_tenant_reviewer",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "control_id",
            "requirement_id",
            name="uq_control_requirement_mappings_control_requirement",
        ),
        Index(
            "ix_control_requirement_mappings_requirement_id",
            "requirement_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "organizations.id",
            ondelete="RESTRICT",
            name="fk_control_requirement_mappings_tenant_id",
        ),
        nullable=False,
    )
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "requirements.id",
            ondelete="RESTRICT",
            name="fk_control_requirement_mappings_requirement_id",
        ),
        nullable=False,
    )
    mapping_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="direct", server_default="direct"
    )
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium"
    )
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unreviewed", server_default="unreviewed"
    )
    source_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ControlAssessment(Base):
    __tablename__ = "control_assessments"
    __table_args__ = (
        CheckConstraint(
            "result IN ('not_assessed', 'planned', 'in_progress', 'implemented', "
            "'not_applicable', 'needs_improvement')",
            name="result_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_control_assessments_tenant_control",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "assessor_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_control_assessments_tenant_assessor",
            ondelete="RESTRICT",
        ),
        Index("ix_control_assessments_control_date", "control_id", "assessment_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "organizations.id", ondelete="RESTRICT", name="fk_control_assessments_tenant_id"
        ),
        nullable=False,
    )
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    assessment_date: Mapped[date] = mapped_column(Date, nullable=False)
    assessor_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    result: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(500), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_review_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ControlStatusHistory(Base):
    __tablename__ = "control_status_history"
    __table_args__ = (
        CheckConstraint(
            "to_status IN ('not_assessed', 'planned', 'in_progress', 'implemented', "
            "'not_applicable', 'needs_improvement')",
            name="to_valid",
        ),
        CheckConstraint(
            "from_status IS NULL OR from_status IN ('not_assessed', 'planned', 'in_progress', "
            "'implemented', 'not_applicable', 'needs_improvement')",
            name="from_valid",
        ),
        CheckConstraint("source IN ('manual', 'assessment')", name="source_valid"),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_control_status_history_tenant_control",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "changed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_control_status_history_tenant_changed_by",
            ondelete="RESTRICT",
        ),
        Index("ix_control_status_history_control_changed_at", "control_id", "changed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "organizations.id", ondelete="RESTRICT", name="fk_control_status_history_tenant_id"
        ),
        nullable=False,
    )
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual", server_default="manual"
    )
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class SoAEntry(Base):
    __tablename__ = "soa_entries"
    __table_args__ = (
        CheckConstraint(
            "applicability IN ('not_assessed', 'applicable', 'not_applicable')",
            name="applicability_valid",
        ),
        CheckConstraint(
            "approval_status IN ('draft', 'approved', 'rejected')",
            name="approval_status_valid",
        ),
        CheckConstraint(
            "(approval_status = 'approved') = (approved_by_membership_id IS NOT NULL) "
            "AND (approval_status = 'approved') = (approved_at IS NOT NULL)",
            name="approval_pair",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "approved_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_soa_entries_tenant_approver",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "requirement_id", name="uq_soa_entries_tenant_requirement"),
        Index("ix_soa_entries_requirement_id", "requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_soa_entries_tenant_id"),
        nullable=False,
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("requirements.id", ondelete="RESTRICT", name="fk_soa_entries_requirement_id"),
        nullable=False,
    )
    applicability: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_assessed", server_default="not_assessed"
    )
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft"
    )
    approved_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class FrameworkVersion(Base):
    __tablename__ = "framework_versions"
    __table_args__ = (
        CheckConstraint("version_label <> ''", name="version_label_not_blank"),
        CheckConstraint("status IN ('draft', 'active', 'retired')", name="status_valid"),
        CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from",
            name="effective_dates_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_framework_versions_tenant_id",
        ),
        ForeignKeyConstraint(
            ["framework_id"],
            ["frameworks.id"],
            ondelete="RESTRICT",
            name="fk_framework_versions_framework_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_framework_versions_tenant_creator",
        ),
        UniqueConstraint(
            "tenant_id",
            "framework_id",
            "version_label",
            name="uq_framework_versions_tenant_framework_label",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_framework_versions_tenant_id_id"),
        Index("ix_framework_versions_tenant_framework", "tenant_id", "framework_id"),
        Index("ix_framework_versions_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    framework_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_label: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="draft", server_default="draft"
    )
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CrossFrameworkMapping(Base):
    __tablename__ = "cross_framework_mappings"
    __table_args__ = (
        CheckConstraint(
            "relationship IN ('equivalent', 'partial', 'related')", name="relationship_valid"
        ),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status_valid"),
        CheckConstraint("source_requirement_id <> target_requirement_id", name="not_self_mapping"),
        CheckConstraint(
            "(status = 'pending') = (reviewed_by_membership_id IS NULL) "
            "AND (status = 'pending') = (reviewed_at IS NULL)",
            name="review_pair_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_cross_framework_mappings_tenant_id",
        ),
        ForeignKeyConstraint(
            ["source_requirement_id"],
            ["requirements.id"],
            ondelete="RESTRICT",
            name="fk_cross_framework_mappings_source",
        ),
        ForeignKeyConstraint(
            ["target_requirement_id"],
            ["requirements.id"],
            ondelete="RESTRICT",
            name="fk_cross_framework_mappings_target",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_cross_framework_mappings_tenant_creator",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reviewed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_cross_framework_mappings_tenant_reviewer",
        ),
        UniqueConstraint(
            "tenant_id",
            "source_requirement_id",
            "target_requirement_id",
            name="uq_cross_framework_mappings_pair",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_cross_framework_mappings_tenant_id_id"),
        Index("ix_cross_framework_mappings_tenant_status", "tenant_id", "status"),
        Index("ix_cross_framework_mappings_source", "tenant_id", "source_requirement_id"),
        Index("ix_cross_framework_mappings_target", "tenant_id", "target_requirement_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_requirement_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    target_requirement_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    relationship: Mapped[str] = mapped_column(String(20), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    created_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reviewed_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
