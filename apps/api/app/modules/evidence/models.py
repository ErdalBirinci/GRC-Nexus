"""Phase 4 evidence metadata and version models."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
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

EVIDENCE_STATUSES = "'draft', 'submitted', 'reviewed', 'rejected', 'expired', 'archived'"
REVIEWED_STATUSES = "'reviewed', 'rejected'"
SCAN_STATUSES = "'not_scanned', 'clean', 'infected', 'scan_failed'"
EVIDENCE_LINK_ENTITY_TYPES = (
    "'risk', 'vendor', 'processing_activity', 'audit', 'control', 'requirement'"
)


class EvidenceItem(Base):
    __tablename__ = "evidence_items"
    __table_args__ = (
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint(f"status IN ({EVIDENCE_STATUSES})", name="status_valid"),
        CheckConstraint(
            f"(status IN ({REVIEWED_STATUSES})) = (reviewed_at IS NOT NULL)",
            name="review_pair_valid",
        ),
        CheckConstraint(
            "(reviewed_at IS NULL) = (reviewed_by_membership_id IS NULL)",
            name="reviewer_pair_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_evidence_items_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_evidence_items_tenant_owner",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            ondelete="RESTRICT",
            name="fk_evidence_items_tenant_control",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reviewed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_evidence_items_tenant_reviewer",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_evidence_items_tenant_id_id"),
        Index("ix_evidence_items_tenant_status", "tenant_id", "status"),
        Index("ix_evidence_items_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(String(200), nullable=True)
    collected_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    review_due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft"
    )
    owner_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    control_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("requirements.id", ondelete="RESTRICT", name="fk_evidence_items_requirement_id"),
        nullable=True,
    )
    reviewed_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class EvidenceVersion(Base):
    __tablename__ = "evidence_versions"
    __table_args__ = (
        CheckConstraint("version_number >= 1", name="version_number_valid"),
        CheckConstraint("size_bytes > 0", name="size_valid"),
        CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name="sha256_format"),
        CheckConstraint(f"scan_status IN ({SCAN_STATUSES})", name="scan_status_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_evidence_versions_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_id"],
            ["evidence_items.tenant_id", "evidence_items.id"],
            ondelete="CASCADE",
            name="fk_evidence_versions_tenant_evidence",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "uploaded_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_evidence_versions_tenant_uploader",
        ),
        UniqueConstraint(
            "tenant_id", "evidence_id", "version_number", name="uq_evidence_versions_number"
        ),
        UniqueConstraint("tenant_id", "id", name="uq_evidence_versions_tenant_id_id"),
        Index("ix_evidence_versions_evidence_id", "evidence_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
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


class EvidenceLink(Base):
    __tablename__ = "evidence_links"
    __table_args__ = (
        CheckConstraint(f"entity_type IN ({EVIDENCE_LINK_ENTITY_TYPES})", name="entity_type_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_evidence_links_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_id"],
            ["evidence_items.tenant_id", "evidence_items.id"],
            ondelete="CASCADE",
            name="fk_evidence_links_tenant_evidence",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "linked_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_evidence_links_tenant_linked_by",
        ),
        UniqueConstraint(
            "tenant_id",
            "evidence_id",
            "entity_type",
            "entity_id",
            name="uq_evidence_links_target",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_evidence_links_tenant_id_id"),
        Index("ix_evidence_links_tenant_evidence", "tenant_id", "evidence_id"),
        Index(
            "ix_evidence_links_tenant_entity",
            "tenant_id",
            "entity_type",
            "entity_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    linked_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
