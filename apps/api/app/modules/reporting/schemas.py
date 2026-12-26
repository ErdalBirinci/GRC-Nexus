"""Phase 6 reporting API schemas."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

ReportItemKind = Literal[
    "action",
    "finding",
    "evidence",
    "document",
    "risk_treatment",
    "control_review",
]


class ReportCategory(StrEnum):
    CONTROLS = "controls"
    RISKS = "risks"
    EVIDENCE = "evidence"
    DOCUMENTS = "documents"
    AUDITS = "audits"
    AUDIT_CONTROLS = "audit_controls"
    FINDINGS = "findings"
    ACTIONS = "actions"


class ReportExportName(StrEnum):
    CONTROLS = "controls"
    RISKS = "risks"
    EVIDENCE = "evidence"
    DOCUMENTS = "documents"
    AUDITS = "audits"
    AUDIT_CONTROLS = "audit_controls"
    FINDINGS = "findings"
    ACTIONS = "actions"


class ControlSummary(BaseModel):
    total: int
    by_status: dict[str, int]
    implemented: int
    not_assessed: int
    needs_improvement: int
    assessment_coverage_percent: float | None
    implementation_rate_percent: float | None
    overdue_reviews: int
    upcoming_reviews: int


class RiskSummary(BaseModel):
    total: int
    open: int
    by_status: dict[str, int]
    high_residual: int
    unscored_residual: int
    overdue_treatments: int


class EvidenceSummary(BaseModel):
    total: int
    by_status: dict[str, int]
    overdue_reviews: int
    upcoming_reviews: int


class DocumentSummary(BaseModel):
    total: int
    by_status: dict[str, int]
    overdue_reviews: int
    upcoming_reviews: int


class AuditSummary(BaseModel):
    total: int
    by_status: dict[str, int]
    audit_controls_total: int
    controls_passed: int
    controls_failed: int
    controls_not_tested: int
    test_pass_rate_percent: float | None
    findings_total: int
    open_findings: int
    overdue_findings: int
    open_findings_by_severity: dict[str, int]
    actions_total: int
    open_actions: int
    overdue_actions: int
    due_soon_actions: int
    actions_by_status: dict[str, int]


class ReportItem(BaseModel):
    kind: ReportItemKind
    id: uuid.UUID
    code: str
    title: str
    status: str
    due_date: date | None
    owner: str | None
    detail: str | None
    href: str
    days_until_due: int | None


class RecentActivityItem(BaseModel):
    id: uuid.UUID
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    actor_display_name: str | None
    occurred_at: datetime


class DashboardRead(BaseModel):
    generated_at: datetime
    as_of_date: date
    window_days: int
    controls: ControlSummary
    risks: RiskSummary
    evidence: EvidenceSummary
    documents: DocumentSummary
    audits: AuditSummary
    overdue_items: list[ReportItem]
    upcoming_items: list[ReportItem]
    recent_activity: list[RecentActivityItem]


class ReportRecord(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    status: str
    owner: str | None
    due_date: date | None
    detail: str | None
    href: str


class DrilldownRead(BaseModel):
    category: ReportCategory
    filter: str
    generated_at: datetime
    total: int
    items: list[ReportRecord]


class MetricDefinition(BaseModel):
    key: str
    label: str
    category: str
    formula: str
    notes: str
    source: str


class MetricDefinitionListResponse(BaseModel):
    items: list[MetricDefinition]
