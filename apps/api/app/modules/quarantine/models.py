"""Model for files isolated by the malware scanning gate."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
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

QUARANTINE_SOURCE_TYPES = "'evidence', 'document'"
QUARANTINE_STATUSES = "'quarantined', 'purged'"


class QuarantinedUpload(Base):
    __tablename__ = "quarantined_uploads"
    __table_args__ = (
        CheckConstraint(f"source_type IN ({QUARANTINE_SOURCE_TYPES})", name="source_type_valid"),
        CheckConstraint(f"status IN ({QUARANTINE_STATUSES})", name="status_valid"),
        CheckConstraint("size_bytes > 0", name="size_valid"),
        CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name="sha256_format"),
        CheckConstraint(
            "(purged_at IS NULL) = (purged_by_membership_id IS NULL)",
            name="purged_pair_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_quarantined_uploads_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "uploaded_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_quarantined_uploads_tenant_uploader",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "purged_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_quarantined_uploads_tenant_purger",
        ),
        UniqueConstraint("storage_key", name="uq_quarantined_uploads_storage_key"),
        UniqueConstraint("tenant_id", "id", name="uq_quarantined_uploads_tenant_id_id"),
        Index(
            "ix_quarantined_uploads_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_quarantined_uploads_tenant_source",
            "tenant_id",
            "source_type",
            "source_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="quarantined", server_default="quarantined"
    )
    uploaded_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    purged_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
