"""In-app notification and approval request models."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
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

APPROVAL_RESOURCE_TYPES = "'document', 'evidence', 'risk_acceptance', 'vendor', 'asset'"
APPROVAL_STATUSES = "'pending', 'approved', 'rejected'"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        CheckConstraint("btrim(body) <> ''", name="body_not_blank"),
        CheckConstraint(
            "category IS NULL OR category ~ '^[a-z][a-z0-9_.-]{0,31}$'",
            name="category_format",
        ),
        CheckConstraint(
            "link_path IS NULL OR link_path LIKE '/%'",
            name="link_path_format",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_notifications_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "recipient_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="CASCADE",
            name="fk_notifications_tenant_recipient",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_notifications_tenant_id_id"),
        Index(
            "ix_notifications_tenant_recipient_created",
            "tenant_id",
            "recipient_membership_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    recipient_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    link_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    __table_args__ = (
        CheckConstraint(
            f"resource_type IN ({APPROVAL_RESOURCE_TYPES})", name="resource_type_valid"
        ),
        CheckConstraint("btrim(title) <> ''", name="title_not_blank"),
        CheckConstraint("btrim(reason) <> ''", name="reason_not_blank"),
        CheckConstraint(f"status IN ({APPROVAL_STATUSES})", name="status_valid"),
        CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL AND decided_by_membership_id IS NULL)",
            name="pending_decision_pair_valid",
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_membership_id IS NULL)",
            name="decider_pair_valid",
        ),
        CheckConstraint(
            "status = 'pending' OR (decision_note IS NOT NULL AND btrim(decision_note) <> '')",
            name="decision_note_required",
        ),
        CheckConstraint(
            "decided_by_membership_id IS NULL OR "
            "decided_by_membership_id <> requested_by_membership_id",
            name="self_approval_forbidden",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_approval_requests_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_approval_requests_tenant_requester",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decided_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_approval_requests_tenant_decider",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_approval_requests_tenant_id_id"),
        Index(
            "ix_approval_requests_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_approval_requests_tenant_resource",
            "tenant_id",
            "resource_type",
            "resource_id",
        ),
        Index(
            "ix_approval_requests_tenant_requester",
            "tenant_id",
            "requested_by_membership_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    requested_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    decided_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
