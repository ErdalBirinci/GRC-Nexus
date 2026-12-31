"""Vendor risk API schemas."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

_VENDOR_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class VendorCategory(StrEnum):
    SOFTWARE = "software"
    CLOUD = "cloud"
    SERVICES = "services"
    INFRASTRUCTURE = "infrastructure"
    OTHER = "other"


class VendorCriticality(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class VendorStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    UNDER_REVIEW = "under_review"
    TERMINATED = "terminated"


class AssessmentRiskRating(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AssessmentStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def normalize_vendor_code(value: str) -> str:
    normalized = _strip_required(value, "Vendor code").upper()
    if not _VENDOR_CODE_PATTERN.fullmatch(normalized):
        raise ValueError(
            "Vendor code must contain 2-64 letters, digits, dots, underscores or hyphens."
        )
    return normalized


def normalize_contact_email(value: str | None) -> str | None:
    normalized = _strip_optional(value)
    if normalized is None:
        return None
    normalized = normalized.lower()
    if len(normalized) > 320 or not _EMAIL_PATTERN.fullmatch(normalized):
        raise ValueError("Contact email must be a valid email address.")
    return normalized


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class VendorAssessmentRead(BaseModel):
    id: uuid.UUID
    vendor_id: uuid.UUID
    assessment_date: date
    risk_rating: AssessmentRiskRating
    status: AssessmentStatus
    summary: str
    assessed_by: MembershipRef
    next_review_at: date | None
    created_at: datetime


class VendorRead(BaseModel):
    id: uuid.UUID
    vendor_code: str
    name: str
    category: VendorCategory
    description: str | None
    criticality: VendorCriticality
    status: VendorStatus
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    owner: MembershipRef | None
    next_review_at: date | None
    assessment_count: int
    created_at: datetime
    updated_at: datetime


class VendorDetailRead(VendorRead):
    assessments: list[VendorAssessmentRead]


class VendorListResponse(BaseModel):
    items: list[VendorRead]
    total: int
    limit: int
    offset: int


class VendorAssessmentListResponse(BaseModel):
    items: list[VendorAssessmentRead]


class VendorCreate(BaseModel):
    vendor_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    category: VendorCategory = VendorCategory.OTHER
    description: str | None = Field(default=None, max_length=5000)
    criticality: VendorCriticality = VendorCriticality.MEDIUM
    status: VendorStatus = VendorStatus.ACTIVE
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: str | None = Field(default=None, max_length=320)
    contact_phone: str | None = Field(default=None, max_length=60)
    owner_membership_id: uuid.UUID | None = None
    next_review_at: date | None = None

    @field_validator("vendor_code")
    @classmethod
    def validate_vendor_code(cls, value: str) -> str:
        return normalize_vendor_code(value)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _strip_required(value, "Name")

    @field_validator("description", "contact_name", "contact_phone")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("contact_email")
    @classmethod
    def validate_contact_email(cls, value: str | None) -> str | None:
        return normalize_contact_email(value)


class VendorUpdate(BaseModel):
    vendor_code: str | None = Field(default=None, min_length=2, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category: VendorCategory | None = None
    description: str | None = Field(default=None, max_length=5000)
    criticality: VendorCriticality | None = None
    status: VendorStatus | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: str | None = Field(default=None, max_length=320)
    contact_phone: str | None = Field(default=None, max_length=60)
    owner_membership_id: uuid.UUID | None = None
    next_review_at: date | None = None

    @field_validator("vendor_code")
    @classmethod
    def validate_vendor_code(cls, value: str | None) -> str | None:
        return normalize_vendor_code(value) if value is not None else None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        return _strip_required(value, "Name") if value is not None else None

    @field_validator("description", "contact_name", "contact_phone")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("contact_email")
    @classmethod
    def validate_contact_email(cls, value: str | None) -> str | None:
        return normalize_contact_email(value)

    @model_validator(mode="after")
    def validate_update(self) -> "VendorUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in ("vendor_code", "name", "category", "criticality", "status"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self


class VendorAssessmentCreate(BaseModel):
    assessment_date: date
    risk_rating: AssessmentRiskRating
    status: AssessmentStatus = AssessmentStatus.COMPLETED
    summary: str = Field(min_length=1, max_length=5000)
    assessed_by_membership_id: uuid.UUID | None = None
    next_review_at: date | None = None

    @field_validator("summary")
    @classmethod
    def clean_summary(cls, value: str) -> str:
        return _strip_required(value, "Summary")

    @model_validator(mode="after")
    def validate_dates(self) -> "VendorAssessmentCreate":
        if self.next_review_at is not None and self.next_review_at < self.assessment_date:
            raise ValueError("Next review date must not be before the assessment date.")
        return self


class QuestionnaireStatus(StrEnum):
    DRAFT = "draft"
    SENT = "sent"
    COMPLETED = "completed"


class QuestionnaireAnswerOption(StrEnum):
    YES = "yes"
    PARTIAL = "partial"
    NO = "no"
    NOT_APPLICABLE = "not_applicable"


class QuestionnaireQuestionRead(BaseModel):
    code: str
    text: str
    answer: QuestionnaireAnswerOption | None = None
    score: int | None = None


class VendorQuestionnaireCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        return _strip_required(value, "Title")


class QuestionnaireAnswerInput(BaseModel):
    question_code: str = Field(min_length=1, max_length=32)
    answer: QuestionnaireAnswerOption

    @field_validator("question_code")
    @classmethod
    def clean_question_code(cls, value: str) -> str:
        return _strip_required(value, "Question code").upper()


class VendorQuestionnaireSubmit(BaseModel):
    answers: list[QuestionnaireAnswerInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_questions(self) -> "VendorQuestionnaireSubmit":
        codes = [item.question_code for item in self.answers]
        if len(codes) != len(set(codes)):
            raise ValueError("Each questionnaire question must be answered once.")
        return self


class VendorQuestionnaireRead(BaseModel):
    id: uuid.UUID
    vendor_id: uuid.UUID
    title: str
    status: QuestionnaireStatus
    due_date: date | None
    sent_at: datetime | None
    completed_at: datetime | None
    score: int | None
    risk_rating: AssessmentRiskRating | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class VendorQuestionnaireDetailRead(VendorQuestionnaireRead):
    questions: list[QuestionnaireQuestionRead]


class VendorQuestionnaireListResponse(BaseModel):
    items: list[VendorQuestionnaireRead]
