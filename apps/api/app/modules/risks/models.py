"""Phase 3 risk management models: categories, risks, control links and treatments."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base
from app.modules.assets.models import Asset  # noqa: F401 - registers asset FK target

RISK_STATUS_CHECK = (
    "status IN ('identified', 'assessing', 'treatment_planned', 'in_treatment', "
    "'accepted', 'closed')"
)
RISK_STATUS_VALUES = (
    "'identified', 'assessing', 'treatment_planned', 'in_treatment', 'accepted', 'closed'"
)
TREATMENT_STATUS_VALUES = "'planned', 'in_progress', 'completed', 'cancelled'"
RELATIONSHIP_TYPE_VALUES = "'mitigating', 'detective', 'supporting'"
RISK_ACCEPTANCE_STATUSES = "'pending', 'approved', 'rejected'"


class RiskCategory(Base):
    __tablename__ = "risk_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_risk_categories_tenant_name"),
        UniqueConstraint("tenant_id", "id", name="uq_risk_categories_tenant_id_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_risk_categories_tenant_id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Risk(Base):
    __tablename__ = "risks"
    __table_args__ = (
        CheckConstraint("risk_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint(RISK_STATUS_CHECK, name="status_valid"),
        CheckConstraint(
            "treatment_option IS NULL OR treatment_option IN "
            "('avoid', 'mitigate', 'transfer', 'accept')",
            name="treatment_option_valid",
        ),
        CheckConstraint(
            "inherent_likelihood BETWEEN 1 AND 5 AND inherent_impact BETWEEN 1 AND 5",
            name="inherent_values_valid",
        ),
        CheckConstraint(
            "inherent_score = inherent_likelihood * inherent_impact",
            name="inherent_score_matches",
        ),
        CheckConstraint(
            "((residual_likelihood IS NULL AND residual_impact IS NULL "
            "AND residual_score IS NULL) OR (residual_likelihood BETWEEN 1 AND 5 "
            "AND residual_impact BETWEEN 1 AND 5 "
            "AND residual_score = residual_likelihood * residual_impact))",
            name="residual_pair_score",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["risk_categories.tenant_id", "risk_categories.id"],
            name="fk_risks_tenant_category",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risks_tenant_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["assets.tenant_id", "assets.id"],
            name="fk_risks_tenant_asset",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "risk_code", name="uq_risks_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_risks_tenant_id_id"),
        Index("ix_risks_tenant_status", "tenant_id", "status"),
        Index("ix_risks_tenant_owner", "tenant_id", "owner_membership_id"),
        Index("ix_risks_asset_id", "asset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_risks_tenant_id"),
        nullable=False,
    )
    risk_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    risk_statement: Mapped[str] = mapped_column(Text, nullable=False)
    cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    event: Mapped[str | None] = mapped_column(Text, nullable=True)
    consequence: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    treatment_option: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="identified", server_default="identified"
    )
    inherent_likelihood: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    inherent_impact: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    inherent_score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    residual_likelihood: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    residual_impact: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    residual_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    scoring_model_version: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="likelihood-impact-v1",
        server_default="likelihood-impact-v1",
    )
    review_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class RiskControl(Base):
    __tablename__ = "risk_controls"
    __table_args__ = (
        CheckConstraint(
            f"relationship_type IN ({RELATIONSHIP_TYPE_VALUES})",
            name="relationship_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_controls_tenant_risk",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            name="fk_risk_controls_tenant_control",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "risk_id",
            "control_id",
            name="uq_risk_controls_risk_control",
        ),
        Index("ix_risk_controls_control_id", "control_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_risk_controls_tenant_id"),
        nullable=False,
    )
    risk_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    relationship_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="mitigating", server_default="mitigating"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class RiskTreatment(Base):
    __tablename__ = "risk_treatments"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({TREATMENT_STATUS_VALUES})",
            name="status_valid",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_treatments_tenant_risk",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_treatments_tenant_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_risk_treatments_risk_id", "risk_id"),
        Index("ix_risk_treatments_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT", name="fk_risk_treatments_tenant_id"),
        nullable=False,
    )
    risk_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    treatment_description: Mapped[str] = mapped_column(Text, nullable=False)
    owner_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="planned", server_default="planned"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class RiskStatusHistory(Base):
    __tablename__ = "risk_status_history"
    __table_args__ = (
        CheckConstraint(f"to_status IN ({RISK_STATUS_VALUES})", name="to_valid"),
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({RISK_STATUS_VALUES})",
            name="from_valid",
        ),
        CheckConstraint("source IN ('manual', 'treatment')", name="source_valid"),
        ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_status_history_tenant_risk",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "changed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_status_history_tenant_changed_by",
            ondelete="RESTRICT",
        ),
        Index("ix_risk_status_history_risk_changed_at", "risk_id", "changed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "organizations.id", ondelete="RESTRICT", name="fk_risk_status_history_tenant_id"
        ),
        nullable=False,
    )
    risk_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    changed_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual", server_default="manual"
    )
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class RiskAcceptance(Base):
    __tablename__ = "risk_acceptances"
    __table_args__ = (
        CheckConstraint("btrim(justification) <> ''", name="justification_not_blank"),
        CheckConstraint(
            f"status IN ({RISK_ACCEPTANCE_STATUSES})",
            name="status_valid",
        ),
        CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL)", name="decided_time_pair_valid"
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_membership_id IS NULL)",
            name="decided_by_pair_valid",
        ),
        CheckConstraint(
            "decided_by_membership_id IS NULL OR "
            "decided_by_membership_id <> requested_by_membership_id",
            name="no_self_decision",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            name="fk_risk_acceptances_tenant_id",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "risk_id"],
            ["risks.tenant_id", "risks.id"],
            name="fk_risk_acceptances_tenant_risk",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requested_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_acceptances_tenant_requested_by",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "decided_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            name="fk_risk_acceptances_tenant_decided_by",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_risk_acceptances_tenant_id_id"),
        Index("ix_risk_acceptances_tenant_risk_status", "tenant_id", "risk_id", "status"),
        Index("ix_risk_acceptances_risk_id", "risk_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    risk_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    requested_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    justification: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    decided_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
