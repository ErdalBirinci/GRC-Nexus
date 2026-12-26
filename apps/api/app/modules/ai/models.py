"""AI draft storage model. Drafts never mutate domain records."""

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base


class AIDraft(Base):
    __tablename__ = "ai_drafts"
    __table_args__ = (
        CheckConstraint("btrim(prompt) <> ''", name="prompt_not_blank"),
        CheckConstraint("btrim(draft_text) <> ''", name="draft_text_not_blank"),
        CheckConstraint("btrim(provider) <> ''", name="provider_not_blank"),
        CheckConstraint("model IS NULL OR btrim(model) <> ''", name="model_not_blank"),
        CheckConstraint("jsonb_typeof(citations) = 'array'", name="citations_array"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_ai_drafts_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_ai_drafts_tenant_user_membership",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_ai_drafts_tenant_id_id"),
        Index("ix_ai_drafts_tenant_created_at", "tenant_id", "created_at"),
        Index("ix_ai_drafts_tenant_user", "tenant_id", "user_membership_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    user_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    draft_text: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
