"""Privacy operations API schemas."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


class LawfulBasis(StrEnum):
    CONSENT = "consent"
    CONTRACT = "contract"
    LEGAL_OBLIGATION = "legal_obligation"
    VITAL_INTERESTS = "vital_interests"
    PUBLIC_TASK = "public_task"
    LEGITIMATE_INTERESTS = "legitimate_interests"


class ControllerRole(StrEnum):
    CONTROLLER = "controller"
    JOINT_CONTROLLER = "joint_controller"
    PROCESSOR = "processor"


class ProcessingActivityStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    UNDER_REVIEW = "under_review"
    RETIRED = "retired"


class DpiaStatus(StrEnum):
    SCREENING = "screening"
    IN_PROGRESS = "in_progress"
    PENDING_DPO = "pending_dpo"
    APPROVED = "approved"
    REJECTED = "rejected"


class DpiaScreening(StrEnum):
    NOT_REQUIRED = "not_required"
    REQUIRED = "required"
    PRIOR_CONSULTATION = "prior_consultation"


class PrivacyRiskRating(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DsrType(StrEnum):
    ACCESS = "access"
    RECTIFICATION = "rectification"
    ERASURE = "erasure"
    RESTRICTION = "restriction"
    PORTABILITY = "portability"
    OBJECTION = "objection"
    AUTOMATED_DECISION = "automated_decision"


class DsrStatus(StrEnum):
    RECEIVED = "received"
    IDENTITY_VERIFICATION = "identity_verification"
    IN_PROGRESS = "in_progress"
    AWAITING_PROCESSOR = "awaiting_processor"
    COMPLETED = "completed"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


CLOSED_DSR_STATUSES = frozenset({DsrStatus.COMPLETED, DsrStatus.REJECTED, DsrStatus.WITHDRAWN})
_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


def _clean_code(value: str, field: str) -> str:
    normalized = _strip_required(value, field).upper()
    if not _CODE_PATTERN.fullmatch(normalized):
        raise ValueError(
            f"{field} must start with a letter or digit and use only letters, digits, "
            "dots, underscores or hyphens (2-64 characters)."
        )
    return normalized


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def compute_dsr_due_date(received_at: date) -> date:
    """Return the default one-month response deadline used by this build (30 days)."""

    from datetime import timedelta

    return received_at + timedelta(days=30)


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class ProcessingActivityRead(BaseModel):
    id: uuid.UUID
    activity_code: str
    name: str
    purpose: str
    lawful_basis: LawfulBasis
    controller_role: ControllerRole
    special_category_data: bool
    data_subject_categories: str
    personal_data_categories: str
    systems: str | None
    retention_period: str
    transfer_mechanism: str | None
    vendor_id: uuid.UUID | None
    owner: MembershipRef | None
    status: ProcessingActivityStatus
    last_reviewed_at: date | None
    next_review_at: date | None
    dpia_count: int
    created_at: datetime
    updated_at: datetime


class ProcessingActivityListResponse(BaseModel):
    items: list[ProcessingActivityRead]
    total: int
    limit: int
    offset: int


class ProcessingActivityCreate(BaseModel):
    activity_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=4000)
    lawful_basis: LawfulBasis
    controller_role: ControllerRole = ControllerRole.CONTROLLER
    special_category_data: bool = False
    data_subject_categories: str = Field(min_length=1, max_length=2000)
    personal_data_categories: str = Field(min_length=1, max_length=2000)
    systems: str | None = Field(default=None, max_length=2000)
    retention_period: str = Field(min_length=1, max_length=200)
    transfer_mechanism: str | None = Field(default=None, max_length=200)
    vendor_id: uuid.UUID | None = None
    owner_membership_id: uuid.UUID | None = None
    status: ProcessingActivityStatus = ProcessingActivityStatus.DRAFT
    last_reviewed_at: date | None = None
    next_review_at: date | None = None

    @field_validator("activity_code")
    @classmethod
    def clean_code(cls, value: str) -> str:
        return _clean_code(value, "Activity code")

    @field_validator("name", "purpose", "data_subject_categories", "personal_data_categories")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        return _strip_required(value, "Field")

    @field_validator("retention_period", "systems", "transfer_mechanism")
    @classmethod
    def clean_optional_or_required(cls, value: str | None, info: object) -> str | None:
        name = getattr(info, "field_name", "")
        if name == "retention_period":
            return _strip_required(value or "", "Retention period")
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_review_dates(self) -> "ProcessingActivityCreate":
        if (
            self.next_review_at is not None
            and self.last_reviewed_at is not None
            and self.next_review_at < self.last_reviewed_at
        ):
            raise ValueError("Next review date must not be before the last reviewed date.")
        return self


class ProcessingActivityUpdate(BaseModel):
    activity_code: str | None = Field(default=None, min_length=2, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    purpose: str | None = Field(default=None, min_length=1, max_length=4000)
    lawful_basis: LawfulBasis | None = None
    controller_role: ControllerRole | None = None
    special_category_data: bool | None = None
    data_subject_categories: str | None = Field(default=None, min_length=1, max_length=2000)
    personal_data_categories: str | None = Field(default=None, min_length=1, max_length=2000)
    systems: str | None = Field(default=None, max_length=2000)
    retention_period: str | None = Field(default=None, min_length=1, max_length=200)
    transfer_mechanism: str | None = Field(default=None, max_length=200)
    vendor_id: uuid.UUID | None = None
    owner_membership_id: uuid.UUID | None = None
    status: ProcessingActivityStatus | None = None
    last_reviewed_at: date | None = None
    next_review_at: date | None = None

    @field_validator("activity_code")
    @classmethod
    def clean_code(cls, value: str | None) -> str | None:
        return _clean_code(value, "Activity code") if value is not None else None

    @field_validator(
        "name",
        "purpose",
        "data_subject_categories",
        "personal_data_categories",
        "retention_period",
    )
    @classmethod
    def clean_required_text(cls, value: str | None) -> str | None:
        return _strip_required(value, "Field") if value is not None else None

    @field_validator("systems", "transfer_mechanism")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "ProcessingActivityUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "activity_code",
            "name",
            "purpose",
            "lawful_basis",
            "controller_role",
            "special_category_data",
            "data_subject_categories",
            "personal_data_categories",
            "retention_period",
            "status",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self


class DpiaRead(BaseModel):
    id: uuid.UUID
    processing_activity_id: uuid.UUID
    activity_code: str
    activity_name: str
    title: str
    status: DpiaStatus
    screening_outcome: DpiaScreening
    risk_rating: PrivacyRiskRating
    necessity_assessment: str
    risk_description: str
    mitigation_measures: str | None
    residual_risk_rating: PrivacyRiskRating | None
    dpo_opinion: str | None
    next_review_at: date | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class DpiaListResponse(BaseModel):
    items: list[DpiaRead]
    total: int
    limit: int
    offset: int


class DpiaCreate(BaseModel):
    processing_activity_id: uuid.UUID
    title: str = Field(min_length=1, max_length=200)
    status: DpiaStatus = DpiaStatus.SCREENING
    screening_outcome: DpiaScreening
    risk_rating: PrivacyRiskRating
    necessity_assessment: str = Field(min_length=1, max_length=6000)
    risk_description: str = Field(min_length=1, max_length=6000)
    mitigation_measures: str | None = Field(default=None, max_length=6000)
    residual_risk_rating: PrivacyRiskRating | None = None
    dpo_opinion: str | None = Field(default=None, max_length=6000)
    next_review_at: date | None = None

    @field_validator("title", "necessity_assessment", "risk_description")
    @classmethod
    def clean_required(cls, value: str) -> str:
        return _strip_required(value, "Field")

    @field_validator("mitigation_measures", "dpo_opinion")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class DpiaUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: DpiaStatus | None = None
    screening_outcome: DpiaScreening | None = None
    risk_rating: PrivacyRiskRating | None = None
    necessity_assessment: str | None = Field(default=None, min_length=1, max_length=6000)
    risk_description: str | None = Field(default=None, min_length=1, max_length=6000)
    mitigation_measures: str | None = Field(default=None, max_length=6000)
    residual_risk_rating: PrivacyRiskRating | None = None
    dpo_opinion: str | None = Field(default=None, max_length=6000)
    next_review_at: date | None = None

    @field_validator("title", "necessity_assessment", "risk_description")
    @classmethod
    def clean_required(cls, value: str | None) -> str | None:
        return _strip_required(value, "Field") if value is not None else None

    @field_validator("mitigation_measures", "dpo_opinion")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "DpiaUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "title",
            "status",
            "screening_outcome",
            "risk_rating",
            "necessity_assessment",
            "risk_description",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self


class DsrRead(BaseModel):
    id: uuid.UUID
    request_code: str
    request_type: DsrType
    requester_name: str
    identity_verified: bool
    received_at: date
    due_at: date
    overdue: bool
    status: DsrStatus
    processing_activity_id: uuid.UUID | None
    activity_code: str | None
    activity_name: str | None
    resolution_summary: str | None
    completed_at: datetime | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class DsrListResponse(BaseModel):
    items: list[DsrRead]
    total: int
    limit: int
    offset: int


class DsrCreate(BaseModel):
    request_code: str = Field(min_length=2, max_length=64)
    request_type: DsrType
    requester_name: str = Field(min_length=1, max_length=200)
    identity_verified: bool = False
    received_at: date
    processing_activity_id: uuid.UUID | None = None

    @field_validator("request_code")
    @classmethod
    def clean_code(cls, value: str) -> str:
        return _clean_code(value, "Request code")

    @field_validator("requester_name")
    @classmethod
    def clean_requester(cls, value: str) -> str:
        return _strip_required(value, "Requester")


class DsrUpdate(BaseModel):
    status: DsrStatus | None = None
    identity_verified: bool | None = None
    resolution_summary: str | None = Field(default=None, max_length=6000)

    @field_validator("resolution_summary")
    @classmethod
    def clean_resolution(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "DsrUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status must not be null.")
        return self
