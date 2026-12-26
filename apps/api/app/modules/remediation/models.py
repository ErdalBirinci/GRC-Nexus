"""Remediation SLA escalation persistence model."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base

ESCALATION_SOURCE_TYPES = (
    "'action', 'dsr', 'dpia_review', 'processing_activity_review', 'vendor_review'"
)
ESCALATION_SEVERITIES = "'low', 'medium', 'high', 'critical'"
ESCALATION_STATUSES = "'open', 'notified', 'resolved'"


class RemediationEscalation(Base):
    __tablename__ = "remediation_escalations"
    __table_args__ = (
        CheckConstraint(f"source_type IN ({ESCALATION_SOURCE_TYPES})", name="source_type_valid"),
        CheckConstraint(f"severity IN ({ESCALATION_SEVERITIES})", name="severity_valid"),
        CheckConstraint(f"status IN ({ESCALATION_STATUSES})", name="status_valid"),
        CheckConstraint("btrim(source_reference) <> ''", name="source_reference_not_blank"),
        CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        CheckConstraint(
            "status <> 'resolved' OR resolved_at IS NOT NULL", name="resolved_time_valid"
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_remediation_escalations_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_remediation_escalations_tenant_owner",
        ),
        UniqueConstraint(
            "tenant_id",
            "source_type",
            "source_id",
            "due_on",
            name="uq_remediation_escalations_source_due",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_remediation_escalations_tenant_id_id"),
        Index(
            "ix_remediation_escalations_tenant_status_due",
            "tenant_id",
            "status",
            "due_on",
        ),
        Index(
            "ix_remediation_escalations_tenant_source",
            "tenant_id",
            "source_type",
            "source_id",
        ),
        Index("ix_remediation_escalations_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
