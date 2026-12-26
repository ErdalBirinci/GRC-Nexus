"""Phase 2 ISMS API schemas."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

_CONTROL_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


class ControlStatus(StrEnum):
    NOT_ASSESSED = "not_assessed"
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    IMPLEMENTED = "implemented"
    NOT_APPLICABLE = "not_applicable"
    NEEDS_IMPROVEMENT = "needs_improvement"


class MappingType(StrEnum):
    DIRECT = "direct"
    PARTIAL = "partial"
    SUPPORTING = "supporting"


class MappingConfidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class MappingReviewStatus(StrEnum):
    UNREVIEWED = "unreviewed"
    REVIEWED = "reviewed"
    REJECTED = "rejected"


class SoAApplicability(StrEnum):
    NOT_ASSESSED = "not_assessed"
    APPLICABLE = "applicable"
    NOT_APPLICABLE = "not_applicable"


class SoAApprovalStatus(StrEnum):
    DRAFT = "draft"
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


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class FrameworkRead(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    publisher: str
    version: str
    jurisdiction: str | None
    source_url: str | None
    license_notes: str | None
    effective_from: date | None
    effective_to: date | None
    status: str
    requirement_count: int


class FrameworkListResponse(BaseModel):
    items: list[FrameworkRead]


class RequirementRead(BaseModel):
    id: uuid.UUID
    framework_id: uuid.UUID
    framework_code: str
    framework_name: str
    framework_version: str
    requirement_code: str
    title: str
    description_or_summary: str
    source_reference: str
    applicability_notes: str | None
    effective_from: date | None
    effective_to: date | None
    status: str


class RequirementListResponse(BaseModel):
    items: list[RequirementRead]
    total: int
    page: int
    page_size: int


class RequirementSummary(BaseModel):
    id: uuid.UUID
    framework_id: uuid.UUID
    framework_code: str
    framework_name: str
    framework_version: str
    requirement_code: str
    title: str
    status: str


class ControlRead(BaseModel):
    id: uuid.UUID
    control_code: str
    title: str
    description: str | None
    control_domain: str | None
    control_type: str | None
    owner: MembershipRef | None
    implementation_status: ControlStatus
    review_date: date | None
    mapping_count: int
    created_at: datetime
    updated_at: datetime


class ControlListResponse(BaseModel):
    items: list[ControlRead]
    total: int
    page: int
    page_size: int


class MappingRead(BaseModel):
    id: uuid.UUID
    control_id: uuid.UUID
    requirement: RequirementSummary
    mapping_type: MappingType
    rationale: str
    confidence: MappingConfidence
    review_status: MappingReviewStatus
    source_reference: str | None
    reviewed_by: MembershipRef | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AssessmentRead(BaseModel):
    id: uuid.UUID
    control_id: uuid.UUID
    assessment_date: date
    assessor: MembershipRef
    result: ControlStatus
    scope: str
    notes: str | None
    next_review_date: date | None
    created_at: datetime
    updated_at: datetime


class StatusHistoryRead(BaseModel):
    id: uuid.UUID
    control_id: uuid.UUID
    from_status: ControlStatus | None
    to_status: ControlStatus
    changed_by: MembershipRef
    changed_at: datetime
    source: str
    note: str | None


class ControlDetailRead(ControlRead):
    mappings: list[MappingRead]
    assessments: list[AssessmentRead]
    status_history: list[StatusHistoryRead]


class ControlCreate(BaseModel):
    control_code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    control_domain: str | None = Field(default=None, max_length=120)
    control_type: str | None = Field(default=None, max_length=60)
    owner_membership_id: uuid.UUID | None = None
    implementation_status: ControlStatus = ControlStatus.NOT_ASSESSED
    review_date: date | None = None

    @field_validator("control_code")
    @classmethod
    def normalize_control_code(cls, value: str) -> str:
        normalized = _strip_required(value, "Control code").upper()
        if not _CONTROL_CODE_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Control code must contain 2-64 letters, digits, dots, underscores or hyphens."
            )
        return normalized

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return _strip_required(value, "Title")

    @field_validator("description", "control_domain", "control_type")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class ControlUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    control_domain: str | None = Field(default=None, max_length=120)
    control_type: str | None = Field(default=None, max_length=60)
    owner_membership_id: uuid.UUID | None = None
    implementation_status: ControlStatus | None = None
    review_date: date | None = None
    status_note: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Title")

    @field_validator("description", "control_domain", "control_type", "status_note")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def require_update(self) -> "ControlUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("Title must not be null.")
        if "implementation_status" in self.model_fields_set and self.implementation_status is None:
            raise ValueError("Implementation status must not be null.")
        return self


class MappingUpsert(BaseModel):
    mapping_type: MappingType = MappingType.DIRECT
    rationale: str = Field(min_length=1, max_length=4000)
    confidence: MappingConfidence = MappingConfidence.MEDIUM
    review_status: MappingReviewStatus = MappingReviewStatus.UNREVIEWED
    source_reference: str | None = Field(default=None, max_length=255)

    @field_validator("rationale")
    @classmethod
    def normalize_rationale(cls, value: str) -> str:
        return _strip_required(value, "Rationale")

    @field_validator("source_reference")
    @classmethod
    def normalize_source(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class AssessmentCreate(BaseModel):
    assessment_date: date
    result: ControlStatus
    scope: str = Field(min_length=1, max_length=500)
    notes: str | None = Field(default=None, max_length=4000)
    next_review_date: date | None = None

    @field_validator("scope")
    @classmethod
    def normalize_scope(cls, value: str) -> str:
        return _strip_required(value, "Scope")

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_dates(self) -> "AssessmentCreate":
        if self.next_review_date is not None and self.next_review_date < self.assessment_date:
            raise ValueError("Next review date must not be before the assessment date.")
        return self


class SoAControlRef(BaseModel):
    id: uuid.UUID
    control_code: str
    title: str
    implementation_status: ControlStatus
    mapping_type: MappingType
    review_status: MappingReviewStatus


class SoAItemRead(BaseModel):
    requirement: RequirementRead
    applicability: SoAApplicability
    rationale: str | None
    approval_status: SoAApprovalStatus
    approved_by: MembershipRef | None
    approved_at: datetime | None
    mapped_controls: list[SoAControlRef]


class SoAListResponse(BaseModel):
    items: list[SoAItemRead]
    total: int
    page: int
    page_size: int


class SoAUpsert(BaseModel):
    applicability: SoAApplicability = SoAApplicability.NOT_ASSESSED
    rationale: str | None = Field(default=None, max_length=4000)
    approval_status: SoAApprovalStatus = SoAApprovalStatus.DRAFT

    @field_validator("rationale")
    @classmethod
    def normalize_rationale(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def require_rationale_for_approval(self) -> "SoAUpsert":
        if self.approval_status is SoAApprovalStatus.APPROVED and not self.rationale:
            raise ValueError("An approved SoA entry requires a rationale.")
        return self


class FrameworkVersionStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    RETIRED = "retired"


class CrossFrameworkRelationship(StrEnum):
    EQUIVALENT = "equivalent"
    PARTIAL = "partial"
    RELATED = "related"


class MappingApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class FrameworkVersionRead(BaseModel):
    id: uuid.UUID
    framework_id: uuid.UUID
    framework_code: str
    framework_name: str
    version_label: str
    status: FrameworkVersionStatus
    published_at: date | None
    effective_from: date | None
    effective_to: date | None
    source_reference: str | None
    change_summary: str | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class FrameworkVersionListResponse(BaseModel):
    items: list[FrameworkVersionRead]
    total: int
    page: int
    page_size: int


class FrameworkVersionCreate(BaseModel):
    framework_id: uuid.UUID
    version_label: str = Field(min_length=1, max_length=64)
    status: FrameworkVersionStatus = FrameworkVersionStatus.DRAFT
    published_at: date | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    source_reference: str | None = Field(default=None, max_length=255)
    change_summary: str | None = Field(default=None, max_length=4000)

    @field_validator("version_label")
    @classmethod
    def normalize_version_label(cls, value: str) -> str:
        return _strip_required(value, "Version label")

    @field_validator("source_reference", "change_summary")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_effective_dates(self) -> "FrameworkVersionCreate":
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to < self.effective_from
        ):
            raise ValueError("Effective end date must not be before the start date.")
        return self


class FrameworkVersionUpdate(BaseModel):
    version_label: str | None = Field(default=None, min_length=1, max_length=64)
    status: FrameworkVersionStatus | None = None
    published_at: date | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    source_reference: str | None = Field(default=None, max_length=255)
    change_summary: str | None = Field(default=None, max_length=4000)

    @field_validator("version_label")
    @classmethod
    def normalize_version_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Version label")

    @field_validator("source_reference", "change_summary")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def require_update(self) -> "FrameworkVersionUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "version_label" in self.model_fields_set and self.version_label is None:
            raise ValueError("Version label must not be null.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("Status must not be null.")
        return self


class CrossFrameworkMappingCreate(BaseModel):
    source_requirement_id: uuid.UUID
    target_requirement_id: uuid.UUID
    relationship: CrossFrameworkRelationship
    rationale: str = Field(min_length=1, max_length=4000)

    @field_validator("rationale")
    @classmethod
    def normalize_rationale(cls, value: str) -> str:
        return _strip_required(value, "Rationale")

    @model_validator(mode="after")
    def validate_distinct_requirements(self) -> "CrossFrameworkMappingCreate":
        if self.source_requirement_id == self.target_requirement_id:
            raise ValueError("A requirement cannot be mapped to itself.")
        return self


class CrossFrameworkMappingReview(BaseModel):
    status: MappingApprovalStatus
    review_note: str | None = Field(default=None, max_length=4000)

    @field_validator("review_note")
    @classmethod
    def normalize_review_note(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_review(self) -> "CrossFrameworkMappingReview":
        if self.status is MappingApprovalStatus.PENDING:
            raise ValueError("Review status must be approved or rejected.")
        if self.status is MappingApprovalStatus.REJECTED and not self.review_note:
            raise ValueError("A rejected mapping requires a review note.")
        return self


class CrossFrameworkMappingRead(BaseModel):
    id: uuid.UUID
    source_requirement: RequirementSummary
    target_requirement: RequirementSummary
    relationship: CrossFrameworkRelationship
    rationale: str
    status: MappingApprovalStatus
    created_by: MembershipRef
    reviewed_by: MembershipRef | None
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime
    updated_at: datetime


class CrossFrameworkMappingListResponse(BaseModel):
    items: list[CrossFrameworkMappingRead]
    total: int
    page: int
    page_size: int
