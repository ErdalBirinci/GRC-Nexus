"""Governance API schemas for AI systems and regulatory updates."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


class AiLifecycleStatus(StrEnum):
    PROPOSED = "proposed"
    DEVELOPMENT = "development"
    PRODUCTION = "production"
    RETIRED = "retired"


class AiRiskClassification(StrEnum):
    MINIMAL = "minimal"
    LIMITED = "limited"
    HIGH = "high"
    UNACCEPTABLE = "unacceptable"


class AiScreeningOutcome(StrEnum):
    NOT_REQUIRED = "not_required"
    REQUIRED = "required"
    PROHIBITED = "prohibited"


class RegulatoryImpactLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class RegulatoryUpdateStatus(StrEnum):
    NEW = "new"
    ASSESSING = "assessing"
    IMPLEMENTED = "implemented"
    DISMISSED = "dismissed"


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def _clean_code(value: str, field: str) -> str:
    normalized = _strip_required(value, field).upper()
    if not _CODE_PATTERN.fullmatch(normalized):
        raise ValueError(
            f"{field} must start with a letter or digit and use only letters, digits, "
            "dots, underscores or hyphens (2-64 characters)."
        )
    return normalized


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class AiSystemRead(BaseModel):
    id: uuid.UUID
    system_code: str
    name: str
    description: str | None
    purpose: str
    provider: str
    lifecycle_status: AiLifecycleStatus
    risk_classification: AiRiskClassification
    screening_outcome: AiScreeningOutcome
    human_oversight: str
    data_categories: str
    model_reference: str | None
    owner: MembershipRef | None
    next_review_at: date | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class AiSystemListResponse(BaseModel):
    items: list[AiSystemRead]
    total: int
    limit: int
    offset: int


class AiSystemCreate(BaseModel):
    system_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    purpose: str = Field(min_length=1, max_length=4000)
    provider: str = Field(min_length=1, max_length=200)
    lifecycle_status: AiLifecycleStatus = AiLifecycleStatus.PROPOSED
    risk_classification: AiRiskClassification = AiRiskClassification.MINIMAL
    screening_outcome: AiScreeningOutcome = AiScreeningOutcome.NOT_REQUIRED
    human_oversight: str = Field(min_length=1, max_length=4000)
    data_categories: str = Field(min_length=1, max_length=4000)
    model_reference: str | None = Field(default=None, max_length=200)
    owner_membership_id: uuid.UUID | None = None
    next_review_at: date | None = None

    @field_validator("system_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return _clean_code(value, "System code")

    @field_validator("name", "purpose", "provider", "human_oversight", "data_categories")
    @classmethod
    def normalize_required(cls, value: str) -> str:
        return _strip_required(value, "Field")

    @field_validator("description", "model_reference")
    @classmethod
    def normalize_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class AiSystemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    purpose: str | None = Field(default=None, min_length=1, max_length=4000)
    provider: str | None = Field(default=None, min_length=1, max_length=200)
    lifecycle_status: AiLifecycleStatus | None = None
    risk_classification: AiRiskClassification | None = None
    screening_outcome: AiScreeningOutcome | None = None
    human_oversight: str | None = Field(default=None, min_length=1, max_length=4000)
    data_categories: str | None = Field(default=None, min_length=1, max_length=4000)
    model_reference: str | None = Field(default=None, max_length=200)
    owner_membership_id: uuid.UUID | None = None
    next_review_at: date | None = None

    @field_validator("name", "purpose", "provider", "human_oversight", "data_categories")
    @classmethod
    def normalize_required(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Field")

    @field_validator("description", "model_reference")
    @classmethod
    def normalize_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def require_update(self) -> "AiSystemUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        required = (
            "name",
            "purpose",
            "provider",
            "lifecycle_status",
            "risk_classification",
            "screening_outcome",
            "human_oversight",
            "data_categories",
        )
        for field_name in required:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self


class RegulatoryUpdateRead(BaseModel):
    id: uuid.UUID
    reference_code: str
    title: str
    regulator: str
    jurisdiction: str
    summary: str
    source_url: str | None
    published_at: date | None
    effective_at: date | None
    impact_level: RegulatoryImpactLevel
    status: RegulatoryUpdateStatus
    impact_assessment: str | None
    affected_framework_id: uuid.UUID | None
    affected_framework_code: str | None
    affected_framework_name: str | None
    owner: MembershipRef | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class RegulatoryUpdateListResponse(BaseModel):
    items: list[RegulatoryUpdateRead]
    total: int
    limit: int
    offset: int


class RegulatoryUpdateCreate(BaseModel):
    reference_code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    regulator: str = Field(min_length=1, max_length=200)
    jurisdiction: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=4000)
    source_url: str | None = Field(default=None, max_length=500)
    published_at: date | None = None
    effective_at: date | None = None
    impact_level: RegulatoryImpactLevel = RegulatoryImpactLevel.MEDIUM
    status: RegulatoryUpdateStatus = RegulatoryUpdateStatus.NEW
    impact_assessment: str | None = Field(default=None, max_length=4000)
    affected_framework_id: uuid.UUID | None = None
    owner_membership_id: uuid.UUID | None = None

    @field_validator("reference_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return _clean_code(value, "Reference code")

    @field_validator("title", "regulator", "jurisdiction", "summary")
    @classmethod
    def normalize_required(cls, value: str) -> str:
        return _strip_required(value, "Field")

    @field_validator("source_url", "impact_assessment")
    @classmethod
    def normalize_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_dates(self) -> "RegulatoryUpdateCreate":
        if (
            self.published_at is not None
            and self.effective_at is not None
            and self.effective_at < self.published_at
        ):
            raise ValueError("Effective date must not be before the publication date.")
        return self


class RegulatoryUpdateUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    regulator: str | None = Field(default=None, min_length=1, max_length=200)
    jurisdiction: str | None = Field(default=None, min_length=1, max_length=120)
    summary: str | None = Field(default=None, min_length=1, max_length=4000)
    source_url: str | None = Field(default=None, max_length=500)
    published_at: date | None = None
    effective_at: date | None = None
    impact_level: RegulatoryImpactLevel | None = None
    status: RegulatoryUpdateStatus | None = None
    impact_assessment: str | None = Field(default=None, max_length=4000)
    affected_framework_id: uuid.UUID | None = None
    owner_membership_id: uuid.UUID | None = None

    @field_validator("title", "regulator", "jurisdiction", "summary")
    @classmethod
    def normalize_required(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Field")

    @field_validator("source_url", "impact_assessment")
    @classmethod
    def normalize_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def require_update(self) -> "RegulatoryUpdateUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        required = ("title", "regulator", "jurisdiction", "summary", "impact_level", "status")
        for field_name in required:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self
