"""Phase 6 reporting API schemas."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class ApprovalQueueSummary(BaseModel):
    audit_plans_pending: int
    action_closures_pending: int
    risk_acceptances_pending: int
    total_pending: int


class SoASummary(BaseModel):
    total: int
    applicable: int
    not_applicable: int
    not_assessed: int
    approved: int
    approval_rate_percent: float | None


class RemediationSummary(BaseModel):
    total: int
    open: int
    overdue_open: int
    resolved: int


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
    approvals: ApprovalQueueSummary
    soa: SoASummary
    remediation: RemediationSummary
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


class ReportScheduleFormat(StrEnum):
    PDF = "pdf"
    CSV = "csv"


class ReportScheduleCadence(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class ReportScheduleReportType(StrEnum):
    DASHBOARD = "dashboard"
    CONTROLS = "controls"
    RISKS = "risks"
    EVIDENCE = "evidence"
    DOCUMENTS = "documents"
    AUDITS = "audits"
    AUDIT_CONTROLS = "audit_controls"
    FINDINGS = "findings"
    ACTIONS = "actions"


def validate_schedule_combination(
    report_type: ReportScheduleReportType, output_format: ReportScheduleFormat
) -> None:
    if (
        output_format is ReportScheduleFormat.PDF
        and report_type is not ReportScheduleReportType.DASHBOARD
    ):
        raise ValueError("PDF schedules are only available for the dashboard report type.")


class ReportScheduleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    report_type: ReportScheduleReportType = ReportScheduleReportType.DASHBOARD
    format: ReportScheduleFormat = ReportScheduleFormat.PDF
    cadence: ReportScheduleCadence = ReportScheduleCadence.WEEKLY
    hour_utc: int = Field(default=6, ge=0, le=23)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Schedule name must not be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_combination(self) -> Self:
        validate_schedule_combination(self.report_type, self.format)
        return self


class ReportScheduleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    report_type: ReportScheduleReportType | None = None
    format: ReportScheduleFormat | None = None
    cadence: ReportScheduleCadence | None = None
    hour_utc: int | None = Field(default=None, ge=0, le=23)
    enabled: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Schedule name must not be blank.")
        return cleaned


class ReportScheduleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    report_type: ReportScheduleReportType
    format: ReportScheduleFormat
    cadence: ReportScheduleCadence
    hour_utc: int
    enabled: bool
    next_run_at: datetime
    last_run_at: datetime | None
    created_by_membership_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ReportScheduleListResponse(BaseModel):
    items: list[ReportScheduleRead]
