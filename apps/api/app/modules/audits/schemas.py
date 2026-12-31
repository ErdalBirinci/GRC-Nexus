"""Phase 5 audit, finding and corrective action API schemas."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.review_state import ReviewState

_AUDIT_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
_FINDING_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
_ACTION_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


class AuditType(StrEnum):
    INTERNAL = "internal"
    EXTERNAL = "external"
    SUPPLIER = "supplier"
    CERTIFICATION = "certification"


class AuditStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class AuditApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AuditApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class AuditControlTestStatus(StrEnum):
    NOT_TESTED = "not_tested"
    IN_PROGRESS = "in_progress"
    PASSED = "passed"
    FAILED = "failed"
    NOT_APPLICABLE = "not_applicable"


class AuditTestResult(StrEnum):
    NOT_TESTED = "not_tested"
    PASSED = "pass"
    FAIL = "fail"
    PARTIAL = "partial"


class FindingSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class FindingStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    READY_FOR_CLOSURE = "ready_for_closure"
    CLOSED = "closed"


class ActionPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ActionStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    PENDING_APPROVAL = "pending_approval"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ActionClosureDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def _normalize_code(value: str, pattern: re.Pattern[str], field: str) -> str:
    normalized = _strip_required(value, field).upper()
    if not pattern.fullmatch(normalized):
        raise ValueError(
            f"{field} must contain 2-64 letters, digits, dots, underscores or hyphens."
        )
    return normalized


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class ControlRef(BaseModel):
    id: uuid.UUID
    control_code: str
    title: str
    implementation_status: str
    control_domain: str | None


class AuditRef(BaseModel):
    id: uuid.UUID
    audit_code: str
    title: str


class FindingRef(BaseModel):
    id: uuid.UUID
    finding_code: str
    title: str


class EvidenceRef(BaseModel):
    id: uuid.UUID
    title: str
    status: str


class AuditControlRead(BaseModel):
    id: uuid.UUID
    audit_id: uuid.UUID
    control: ControlRef
    test_status: AuditControlTestStatus
    notes: str | None
    created_at: datetime
    updated_at: datetime


class AuditTestRead(BaseModel):
    id: uuid.UUID
    audit_id: uuid.UUID
    control: ControlRef
    test_objective: str
    test_procedure: str
    result: AuditTestResult
    tested_by: MembershipRef | None
    tested_at: datetime | None
    notes: str | None
    evidence: EvidenceRef | None
    created_at: datetime
    updated_at: datetime


class ActionCommentRead(BaseModel):
    id: uuid.UUID
    action_id: uuid.UUID
    author: MembershipRef
    comment: str
    created_at: datetime


class ActionEvidenceLinkRead(BaseModel):
    id: uuid.UUID
    action_id: uuid.UUID
    evidence: EvidenceRef
    linked_by: MembershipRef
    created_at: datetime


class FindingRead(BaseModel):
    id: uuid.UUID
    finding_code: str
    audit: AuditRef
    control: ControlRef | None
    title: str
    description: str
    severity: FindingSeverity
    root_cause: str | None
    owner: MembershipRef
    due_date: date
    status: FindingStatus
    closure_notes: str | None
    closed_by: MembershipRef | None
    closed_at: datetime | None
    action_count: int
    open_action_count: int
    created_at: datetime
    updated_at: datetime


class AuditApprovalCreate(BaseModel):
    decision: AuditApprovalDecision
    note: str | None = Field(default=None, max_length=4000)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def require_rejection_note(self) -> "AuditApprovalCreate":
        if self.decision is AuditApprovalDecision.REJECTED and self.note is None:
            raise ValueError("A note is required when rejecting an audit plan.")
        return self


class AuditRead(BaseModel):
    id: uuid.UUID
    audit_code: str
    title: str
    audit_type: AuditType
    scope: str
    criteria: str
    lead_auditor: MembershipRef
    planned_start: date
    planned_end: date
    status: AuditStatus
    approval_status: AuditApprovalStatus
    approval_note: str | None
    approved_by: MembershipRef | None
    approved_at: datetime | None
    control_count: int
    test_count: int
    finding_count: int
    open_finding_count: int
    created_at: datetime
    updated_at: datetime


class AuditDetailRead(AuditRead):
    controls: list[AuditControlRead]
    tests: list[AuditTestRead]
    findings: list[FindingRead]


class AuditListResponse(BaseModel):
    items: list[AuditRead]


class ActionRead(BaseModel):
    id: uuid.UUID
    action_code: str
    title: str
    description: str
    source_type: str
    finding: FindingRef | None
    owner: MembershipRef
    priority: ActionPriority
    status: ActionStatus
    progress_percent: int
    due_date: date
    due_state: ReviewState
    completed_at: datetime | None
    closure_requested_by: MembershipRef | None
    closure_requested_at: datetime | None
    closure_decided_by: MembershipRef | None
    closure_decided_at: datetime | None
    closure_note: str | None
    comments: list[ActionCommentRead]
    evidence_links: list[ActionEvidenceLinkRead]
    created_at: datetime
    updated_at: datetime


class ActionListResponse(BaseModel):
    items: list[ActionRead]


class EvidenceOptionListResponse(BaseModel):
    items: list[EvidenceRef]


class AuditCreate(BaseModel):
    audit_code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    audit_type: AuditType = AuditType.INTERNAL
    scope: str = Field(min_length=1, max_length=4000)
    criteria: str = Field(min_length=1, max_length=4000)
    lead_auditor_membership_id: uuid.UUID
    planned_start: date
    planned_end: date

    @field_validator("audit_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return _normalize_code(value, _AUDIT_CODE_PATTERN, "Audit code")

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return _strip_required(value, "Title")

    @field_validator("scope")
    @classmethod
    def normalize_scope(cls, value: str) -> str:
        return _strip_required(value, "Scope")

    @field_validator("criteria")
    @classmethod
    def normalize_criteria(cls, value: str) -> str:
        return _strip_required(value, "Criteria")

    @model_validator(mode="after")
    def validate_dates(self) -> "AuditCreate":
        if self.planned_end < self.planned_start:
            raise ValueError("Planned end date must not be before the planned start date.")
        return self


class AuditUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    audit_type: AuditType | None = None
    scope: str | None = Field(default=None, min_length=1, max_length=4000)
    criteria: str | None = Field(default=None, min_length=1, max_length=4000)
    lead_auditor_membership_id: uuid.UUID | None = None
    planned_start: date | None = None
    planned_end: date | None = None
    status: AuditStatus | None = None
    resubmit_plan: bool = False

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Title")

    @field_validator("scope")
    @classmethod
    def normalize_scope(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Scope")

    @field_validator("criteria")
    @classmethod
    def normalize_criteria(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Criteria")

    @model_validator(mode="after")
    def validate_update(self) -> "AuditUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "title",
            "audit_type",
            "scope",
            "criteria",
            "lead_auditor_membership_id",
            "planned_start",
            "planned_end",
            "status",
        ):
            if field_name in fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must not be null.")
        return self


class AuditControlUpsert(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class AuditTestCreate(BaseModel):
    control_id: uuid.UUID
    test_objective: str = Field(min_length=1, max_length=4000)
    test_procedure: str = Field(min_length=1, max_length=4000)
    result: AuditTestResult = AuditTestResult.NOT_TESTED
    notes: str | None = Field(default=None, max_length=4000)
    evidence_id: uuid.UUID | None = None

    @field_validator("test_objective")
    @classmethod
    def normalize_objective(cls, value: str) -> str:
        return _strip_required(value, "Test objective")

    @field_validator("test_procedure")
    @classmethod
    def normalize_procedure(cls, value: str) -> str:
        return _strip_required(value, "Test procedure")

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class AuditTestUpdate(BaseModel):
    test_objective: str | None = Field(default=None, min_length=1, max_length=4000)
    test_procedure: str | None = Field(default=None, min_length=1, max_length=4000)
    result: AuditTestResult | None = None
    notes: str | None = Field(default=None, max_length=4000)
    evidence_id: uuid.UUID | None = None

    @field_validator("test_objective")
    @classmethod
    def normalize_objective(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Test objective")

    @field_validator("test_procedure")
    @classmethod
    def normalize_procedure(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Test procedure")

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "AuditTestUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        for field_name in ("test_objective", "test_procedure", "result"):
            if field_name in fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must not be null.")
        return self


class FindingCreate(BaseModel):
    finding_code: str = Field(min_length=2, max_length=64)
    control_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=4000)
    severity: FindingSeverity = FindingSeverity.MEDIUM
    root_cause: str | None = Field(default=None, max_length=4000)
    owner_membership_id: uuid.UUID
    due_date: date

    @field_validator("finding_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return _normalize_code(value, _FINDING_CODE_PATTERN, "Finding code")

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return _strip_required(value, "Title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return _strip_required(value, "Description")

    @field_validator("root_cause")
    @classmethod
    def normalize_root_cause(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class FindingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, min_length=1, max_length=4000)
    severity: FindingSeverity | None = None
    root_cause: str | None = Field(default=None, max_length=4000)
    owner_membership_id: uuid.UUID | None = None
    due_date: date | None = None
    status: FindingStatus | None = None
    closure_notes: str | None = Field(default=None, max_length=4000)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Description")

    @field_validator("root_cause", "closure_notes")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "FindingUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "title",
            "description",
            "severity",
            "owner_membership_id",
            "due_date",
            "status",
        ):
            if field_name in fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must not be null.")
        return self


class ActionCreate(BaseModel):
    action_code: str | None = Field(default=None, min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=4000)
    owner_membership_id: uuid.UUID
    priority: ActionPriority = ActionPriority.MEDIUM
    due_date: date

    @field_validator("action_code")
    @classmethod
    def normalize_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_code(value, _ACTION_CODE_PATTERN, "Action code")

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return _strip_required(value, "Title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return _strip_required(value, "Description")


class ActionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, min_length=1, max_length=4000)
    owner_membership_id: uuid.UUID | None = None
    priority: ActionPriority | None = None
    due_date: date | None = None
    status: ActionStatus | None = None
    progress_percent: int | None = Field(default=None, ge=0, le=100)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Title")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Description")

    @model_validator(mode="after")
    def validate_update(self) -> "ActionUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "title",
            "description",
            "owner_membership_id",
            "priority",
            "due_date",
            "status",
            "progress_percent",
        ):
            if field_name in fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must not be null.")
        return self


class ActionClosureApprovalCreate(BaseModel):
    decision: ActionClosureDecision
    note: str | None = Field(default=None, max_length=4000)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def require_rejection_note(self) -> "ActionClosureApprovalCreate":
        if self.decision is ActionClosureDecision.REJECTED and self.note is None:
            raise ValueError("A note is required when rejecting an action closure.")
        return self


class ActionCommentCreate(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, value: str) -> str:
        return _strip_required(value, "Comment")


class ActionEvidenceLinkCreate(BaseModel):
    evidence_id: uuid.UUID
