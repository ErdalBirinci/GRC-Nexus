"""Phase 5 audit program, finding and corrective action models."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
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
from app.modules.evidence.models import EvidenceItem  # noqa: F401 - registers evidence FK target

AUDIT_TYPES = "'internal', 'external', 'supplier', 'certification'"
AUDIT_STATUSES = "'planned', 'in_progress', 'completed', 'cancelled'"
AUDIT_CONTROL_STATUSES = "'not_tested', 'in_progress', 'passed', 'failed', 'not_applicable'"
AUDIT_TEST_RESULTS = "'not_tested', 'pass', 'fail', 'partial'"
FINDING_SEVERITIES = "'low', 'medium', 'high', 'critical'"
FINDING_STATUSES = "'open', 'in_progress', 'ready_for_closure', 'closed'"
ACTION_PRIORITIES = "'low', 'medium', 'high', 'critical'"
ACTION_STATUSES = "'open', 'in_progress', 'blocked', 'pending_approval', 'completed', 'cancelled'"
ACTION_SOURCE_TYPES = "'finding', 'manual'"


class Audit(Base):
    __tablename__ = "audits"
    __table_args__ = (
        CheckConstraint("audit_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint(f"audit_type IN ({AUDIT_TYPES})", name="type_valid"),
        CheckConstraint(f"status IN ({AUDIT_STATUSES})", name="status_valid"),
        CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')",
            name="approval_status_valid",
        ),
        CheckConstraint(
            "(approval_status IN ('approved', 'rejected')) = (approved_at IS NOT NULL)",
            name="approval_decision_pair_valid",
        ),
        CheckConstraint(
            "(approved_at IS NULL) = (approved_by_membership_id IS NULL)",
            name="approval_approver_pair_valid",
        ),
        CheckConstraint(
            "approval_status <> 'pending' OR approval_note IS NULL",
            name="approval_pending_note_valid",
        ),
        CheckConstraint(
            "approval_status <> 'rejected' OR "
            "(approval_note IS NOT NULL AND btrim(approval_note) <> '')",
            name="approval_rejection_note_required",
        ),
        CheckConstraint("planned_end >= planned_start", name="planned_dates_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_audits_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "approved_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_audits_tenant_approved_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "lead_auditor_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_audits_tenant_lead_auditor",
        ),
        UniqueConstraint("tenant_id", "audit_code", name="uq_audits_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_audits_tenant_id_id"),
        Index("ix_audits_tenant_status", "tenant_id", "status"),
        Index("ix_audits_tenant_lead_auditor", "tenant_id", "lead_auditor_membership_id"),
        Index("ix_audits_tenant_approval", "tenant_id", "approval_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    audit_type: Mapped[str] = mapped_column(String(20), nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    criteria: Mapped[str] = mapped_column(Text, nullable=False)
    lead_auditor_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    planned_start: Mapped[date] = mapped_column(Date, nullable=False)
    planned_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="planned", server_default="planned"
    )
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    approval_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class AuditControl(Base):
    __tablename__ = "audit_controls"
    __table_args__ = (
        CheckConstraint(f"test_status IN ({AUDIT_CONTROL_STATUSES})", name="test_status_valid"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_audit_controls_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "audit_id"],
            ["audits.tenant_id", "audits.id"],
            ondelete="CASCADE",
            name="fk_audit_controls_tenant_audit",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            ondelete="RESTRICT",
            name="fk_audit_controls_tenant_control",
        ),
        UniqueConstraint(
            "tenant_id", "audit_id", "control_id", name="uq_audit_controls_audit_control"
        ),
        Index("ix_audit_controls_audit_id", "audit_id"),
        Index("ix_audit_controls_control_id", "control_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    test_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_tested", server_default="not_tested"
    )
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class AuditTest(Base):
    __tablename__ = "audit_tests"
    __table_args__ = (
        CheckConstraint(f"result IN ({AUDIT_TEST_RESULTS})", name="result_valid"),
        CheckConstraint(
            "(result = 'not_tested') = (tested_at IS NULL)", name="tested_time_pair_valid"
        ),
        CheckConstraint(
            "(tested_at IS NULL) = (tested_by_membership_id IS NULL)",
            name="tested_by_pair_valid",
        ),
        CheckConstraint("test_objective <> ''", name="objective_not_blank"),
        CheckConstraint("test_procedure <> ''", name="procedure_not_blank"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_audit_tests_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "audit_id"],
            ["audits.tenant_id", "audits.id"],
            ondelete="CASCADE",
            name="fk_audit_tests_tenant_audit",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            ondelete="RESTRICT",
            name="fk_audit_tests_tenant_control",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "tested_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_audit_tests_tenant_tester",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_id"],
            ["evidence_items.tenant_id", "evidence_items.id"],
            ondelete="RESTRICT",
            name="fk_audit_tests_tenant_evidence",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_audit_tests_tenant_id_id"),
        Index("ix_audit_tests_audit_id", "audit_id"),
        Index("ix_audit_tests_control_id", "control_id"),
        Index("ix_audit_tests_evidence_id", "evidence_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    test_objective: Mapped[str] = mapped_column(Text, nullable=False)
    test_procedure: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_tested", server_default="not_tested"
    )
    tested_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        CheckConstraint("finding_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint(f"severity IN ({FINDING_SEVERITIES})", name="severity_valid"),
        CheckConstraint(f"status IN ({FINDING_STATUSES})", name="status_valid"),
        CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL)", name="closed_time_pair_valid"
        ),
        CheckConstraint(
            "(closed_at IS NULL) = (closed_by_membership_id IS NULL)",
            name="closed_by_pair_valid",
        ),
        CheckConstraint(
            "status <> 'closed' OR (closure_notes IS NOT NULL AND btrim(closure_notes) <> '')",
            name="closure_notes_required",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_findings_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "audit_id"],
            ["audits.tenant_id", "audits.id"],
            ondelete="RESTRICT",
            name="fk_findings_tenant_audit",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            ondelete="RESTRICT",
            name="fk_findings_tenant_control",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_findings_tenant_owner",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "closed_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_findings_tenant_closed_by",
        ),
        UniqueConstraint("tenant_id", "finding_code", name="uq_findings_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_findings_tenant_id_id"),
        Index("ix_findings_tenant_status", "tenant_id", "status"),
        Index("ix_findings_tenant_owner", "tenant_id", "owner_membership_id"),
        Index("ix_findings_tenant_due", "tenant_id", "due_date"),
        Index("ix_findings_audit_id", "audit_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    finding_code: Mapped[str] = mapped_column(String(64), nullable=False)
    audit_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    control_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="open", server_default="open"
    )
    closure_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Action(Base):
    __tablename__ = "actions"
    __table_args__ = (
        CheckConstraint("action_code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$'", name="code_format"),
        CheckConstraint("title <> ''", name="title_not_blank"),
        CheckConstraint(f"source_type IN ({ACTION_SOURCE_TYPES})", name="source_type_valid"),
        CheckConstraint(
            "(source_type = 'finding') = (finding_id IS NOT NULL)", name="finding_source_pair_valid"
        ),
        CheckConstraint(f"priority IN ({ACTION_PRIORITIES})", name="priority_valid"),
        CheckConstraint(f"status IN ({ACTION_STATUSES})", name="status_valid"),
        CheckConstraint("progress_percent BETWEEN 0 AND 100", name="progress_valid"),
        CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)", name="completed_time_pair_valid"
        ),
        CheckConstraint(
            "status <> 'completed' OR progress_percent = 100", name="completed_progress_valid"
        ),
        CheckConstraint(
            "(closure_requested_by_membership_id IS NULL) = (closure_requested_at IS NULL)",
            name="closure_request_pair_valid",
        ),
        CheckConstraint(
            "(closure_decided_by_membership_id IS NULL) = (closure_decided_at IS NULL)",
            name="closure_decision_pair_valid",
        ),
        CheckConstraint(
            "status <> 'pending_approval' OR (closure_requested_at IS NOT NULL "
            "AND closure_decided_at IS NULL AND progress_percent = 100)",
            name="pending_approval_state_valid",
        ),
        CheckConstraint(
            "status <> 'completed' OR (closure_decided_at IS NOT NULL AND progress_percent = 100)",
            name="completed_decision_valid",
        ),
        CheckConstraint(
            "closure_note IS NULL OR btrim(closure_note) <> ''",
            name="closure_note_not_blank",
        ),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_actions_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "finding_id"],
            ["findings.tenant_id", "findings.id"],
            ondelete="RESTRICT",
            name="fk_actions_tenant_finding",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_actions_tenant_owner",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "closure_requested_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_actions_tenant_closure_requested_by",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "closure_decided_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_actions_tenant_closure_decided_by",
        ),
        UniqueConstraint("tenant_id", "action_code", name="uq_actions_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_actions_tenant_id_id"),
        Index("ix_actions_tenant_status", "tenant_id", "status"),
        Index("ix_actions_tenant_owner", "tenant_id", "owner_membership_id"),
        Index("ix_actions_tenant_due", "tenant_id", "due_date"),
        Index("ix_actions_finding_id", "finding_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    action_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual", server_default="manual"
    )
    finding_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    owner_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default="open"
    )
    progress_percent: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closure_requested_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, nullable=True
    )
    closure_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closure_decided_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    closure_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closure_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ActionComment(Base):
    __tablename__ = "action_comments"
    __table_args__ = (
        CheckConstraint("btrim(comment) <> ''", name="comment_not_blank"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_action_comments_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            ondelete="CASCADE",
            name="fk_action_comments_tenant_action",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "author_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_action_comments_tenant_author",
        ),
        Index("ix_action_comments_action_created", "action_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    action_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    author_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ActionEvidenceLink(Base):
    __tablename__ = "action_evidence_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"],
            ["organizations.id"],
            ondelete="RESTRICT",
            name="fk_action_evidence_links_tenant_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            ondelete="CASCADE",
            name="fk_action_evidence_links_tenant_action",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_id"],
            ["evidence_items.tenant_id", "evidence_items.id"],
            ondelete="RESTRICT",
            name="fk_action_evidence_links_tenant_evidence",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "linked_by_membership_id"],
            ["organization_memberships.tenant_id", "organization_memberships.id"],
            ondelete="RESTRICT",
            name="fk_action_evidence_links_tenant_linked_by",
        ),
        UniqueConstraint("tenant_id", "action_id", "evidence_id", name="uq_action_evidence_links"),
        Index("ix_action_evidence_links_action_id", "action_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    action_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    linked_by_membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
