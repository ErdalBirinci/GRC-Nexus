"""Asset register model used as a linkage target for risks and evidence."""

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

ASSET_TYPES = "'application', 'infrastructure', 'data', 'service', 'people', 'facility', 'other'"
ASSET_CRITICALITIES = "'low', 'medium', 'high', 'critical'"
ASSET_STATUSES = "'active', 'retired'"


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint("asset_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("name <> ''", name="name_not_blank"),
        CheckConstraint(f"asset_type IN ({ASSET_TYPES})", name="type_valid"),
        CheckConstraint(f"criticality IN ({ASSET_CRITICALITIES})", name="criticality_valid"),
        CheckConstraint(f"status IN ({ASSET_STATUSES})", name="status_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_assets_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_assets_tenant_owner",
        ),
        UniqueConstraint("tenant_id", "asset_code", name="uq_assets_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_assets_tenant_id_id"),
        Index("ix_assets_tenant_status", "tenant_id", "status"),
        Index("ix_assets_tenant_type", "tenant_id", "asset_type"),
        Index("ix_assets_tenant_owner", "tenant_id", "owner_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    asset_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    asset_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="other", server_default="other"
    )
    criticality: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default="active"
    )
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
