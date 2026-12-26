"""Phase 4 controlled document register models."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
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

DOCUMENT_TYPES = "'policy', 'procedure', 'standard', 'guideline', 'plan', 'record', 'other'"
DOCUMENT_STATUSES = "'draft', 'in_review', 'approved', 'rejected', 'retired'"
APPROVAL_STATUSES = "'pending', 'approved', 'rejected'"
SCAN_STATUSES = "'not_scanned', 'clean', 'infected', 'scan_failed'"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("document_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$'", name="code_format"),
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint(f"document_type IN ({DOCUMENT_TYPES})", name="document_type_valid"),
        CheckConstraint(f"status IN ({DOCUMENT_STATUSES})", name="status_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_documents_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_documents_tenant_owner",
        ),
        UniqueConstraint("tenant_id", "document_code", name="uq_documents_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_documents_tenant_id_id"),
        Index("ix_documents_tenant_status", "tenant_id", "status"),
        Index("ix_documents_tenant_owner", "tenant_id", "owner_membership_id"),
        Index("ix_documents_tenant_review_due", "tenant_id", "review_due_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_code: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_type: Mapped[str] = mapped_column(String(20), nullable=False)
    owner_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft"
    )
    review_due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        CheckConstraint(
            "version_label ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$'", name="version_label_format"
        ),
        CheckConstraint("size_bytes > 0", name="size_valid"),
        CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name="sha256_format"),
        CheckConstraint(f"scan_status IN ({SCAN_STATUSES})", name="scan_status_valid"),
        CheckConstraint(f"approval_status IN ({APPROVAL_STATUSES})", name="approval_status_valid"),
        CheckConstraint(
            "(approval_status IN ('approved', 'rejected')) = (approved_at IS NOT NULL)",
            name="approval_pair_valid",
        ),
        CheckConstraint(
            "(approved_at IS NULL) = (approved_by_membership_id IS NULL)",
            name="approver_pair_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_document_versions_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            ondelete="CASCADE",
            name="fk_document_versions_tenant_document",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "uploaded_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_document_versions_tenant_uploader",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "approved_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_document_versions_tenant_approver",
        ),
        UniqueConstraint(
            "tenant_id", "document_id", "version_label", name="uq_document_versions_label"
        ),
        UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
        UniqueConstraint("tenant_id", "id", name="uq_document_versions_tenant_id_id"),
        Index("ix_document_versions_document_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_label: Mapped[str] = mapped_column(String(30), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    scan_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_scanned", server_default="not_scanned"
    )
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    uploaded_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    approved_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    change_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
