"""Phase 3 risk management API schemas."""

import re
import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

_RISK_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


class RiskStatus(StrEnum):
    IDENTIFIED = "identified"
    ASSESSING = "assessing"
    TREATMENT_PLANNED = "treatment_planned"
    IN_TREATMENT = "in_treatment"
    ACCEPTED = "accepted"
    CLOSED = "closed"


class TreatmentOption(StrEnum):
    AVOID = "avoid"
    MITIGATE = "mitigate"
    TRANSFER = "transfer"
    ACCEPT = "accept"


class RiskControlRelationship(StrEnum):
    MITIGATING = "mitigating"
    DETECTIVE = "detective"
    SUPPORTING = "supporting"


class TreatmentStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class RiskAcceptanceStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class RiskAcceptanceDecision(StrEnum):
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


class RiskCategoryRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None


class CategorySummary(BaseModel):
    id: uuid.UUID
    name: str


class ControlRef(BaseModel):
    id: uuid.UUID
    control_code: str
    title: str
    implementation_status: str
    control_domain: str | None


class AssetSummary(BaseModel):
    id: uuid.UUID
    asset_code: str
    name: str


class RiskAcceptanceRead(BaseModel):
    id: uuid.UUID
    risk_id: uuid.UUID
    requested_by: MembershipRef
    justification: str
    expires_at: date
    status: RiskAcceptanceStatus
    decided_by: MembershipRef | None
    decision_note: str | None
    requested_at: datetime
    decided_at: datetime | None


class RiskControlLinkRead(BaseModel):
    id: uuid.UUID
    risk_id: uuid.UUID
    control: ControlRef
    relationship_type: RiskControlRelationship
    created_at: datetime
    updated_at: datetime


class RiskTreatmentRead(BaseModel):
    id: uuid.UUID
    risk_id: uuid.UUID
    treatment_description: str
    owner: MembershipRef
    target_date: date
    status: TreatmentStatus
    created_at: datetime
    updated_at: datetime


class RiskStatusHistoryRead(BaseModel):
    id: uuid.UUID
    risk_id: uuid.UUID
    from_status: RiskStatus | None
    to_status: RiskStatus
    changed_by: MembershipRef
    changed_at: datetime
    source: str
    note: str | None


class RiskRead(BaseModel):
    id: uuid.UUID
    risk_code: str
    title: str
    risk_statement: str
    cause: str | None
    event: str | None
    consequence: str | None
    category: CategorySummary
    owner: MembershipRef | None
    asset_id: uuid.UUID | None
    asset: AssetSummary | None
    treatment_option: TreatmentOption | None
    status: RiskStatus
    inherent_likelihood: int
    inherent_impact: int
    inherent_score: int
    residual_likelihood: int | None
    residual_impact: int | None
    residual_score: int | None
    scoring_model_version: str
    review_date: date | None
    control_count: int
    treatment_count: int
    created_at: datetime
    updated_at: datetime


class RiskListResponse(BaseModel):
    items: list[RiskRead]


class RiskDetailRead(RiskRead):
    controls: list[RiskControlLinkRead]
    treatments: list[RiskTreatmentRead]
    status_history: list[RiskStatusHistoryRead]
    acceptances: list[RiskAcceptanceRead]


class RiskCategoryListResponse(BaseModel):
    items: list[RiskCategoryRead]


class RiskCreate(BaseModel):
    risk_code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    risk_statement: str = Field(min_length=1, max_length=4000)
    cause: str | None = Field(default=None, max_length=4000)
    event: str | None = Field(default=None, max_length=4000)
    consequence: str | None = Field(default=None, max_length=4000)
    category_id: uuid.UUID
    owner_membership_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    treatment_option: TreatmentOption | None = None
    status: RiskStatus = RiskStatus.IDENTIFIED
    inherent_likelihood: int = Field(ge=1, le=5)
    inherent_impact: int = Field(ge=1, le=5)
    residual_likelihood: int | None = Field(default=None, ge=1, le=5)
    residual_impact: int | None = Field(default=None, ge=1, le=5)
    review_date: date | None = None

    @field_validator("risk_code")
    @classmethod
    def normalize_risk_code(cls, value: str) -> str:
        normalized = _strip_required(value, "Risk code").upper()
        if not _RISK_CODE_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Risk code must contain 2-64 letters, digits, dots, underscores or hyphens."
            )
        return normalized

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return _strip_required(value, "Title")

    @field_validator("risk_statement")
    @classmethod
    def normalize_statement(cls, value: str) -> str:
        return _strip_required(value, "Risk statement")

    @field_validator("cause", "event", "consequence")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_residual_pair(self) -> "RiskCreate":
        if (self.residual_likelihood is None) != (self.residual_impact is None):
            raise ValueError("Residual likelihood and impact must both be set or both be empty.")
        return self


class RiskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    risk_statement: str | None = Field(default=None, min_length=1, max_length=4000)
    cause: str | None = Field(default=None, max_length=4000)
    event: str | None = Field(default=None, max_length=4000)
    consequence: str | None = Field(default=None, max_length=4000)
    category_id: uuid.UUID | None = None
    owner_membership_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    treatment_option: TreatmentOption | None = None
    status: RiskStatus | None = None
    inherent_likelihood: int | None = Field(default=None, ge=1, le=5)
    inherent_impact: int | None = Field(default=None, ge=1, le=5)
    residual_likelihood: int | None = Field(default=None, ge=1, le=5)
    residual_impact: int | None = Field(default=None, ge=1, le=5)
    review_date: date | None = None
    status_note: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Title")

    @field_validator("risk_statement")
    @classmethod
    def normalize_statement(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Risk statement")

    @field_validator("cause", "event", "consequence", "status_note")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "RiskUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "title",
            "risk_statement",
            "category_id",
            "status",
            "inherent_likelihood",
            "inherent_impact",
        ):
            if field_name in fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must not be null.")
        if ("inherent_likelihood" in fields) != ("inherent_impact" in fields):
            raise ValueError("Provide both inherent likelihood and impact.")
        if "residual_likelihood" in fields or "residual_impact" in fields:
            if "residual_likelihood" not in fields or "residual_impact" not in fields:
                raise ValueError("Provide both residual likelihood and impact, or clear both.")
            if (self.residual_likelihood is None) != (self.residual_impact is None):
                raise ValueError(
                    "Residual likelihood and impact must both be set or both be empty."
                )
        return self


class RiskControlLinkUpsert(BaseModel):
    relationship_type: RiskControlRelationship = RiskControlRelationship.MITIGATING


class RiskTreatmentCreate(BaseModel):
    treatment_description: str = Field(min_length=1, max_length=4000)
    owner_membership_id: uuid.UUID
    target_date: date
    status: TreatmentStatus = TreatmentStatus.PLANNED

    @field_validator("treatment_description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return _strip_required(value, "Treatment description")


class RiskAcceptanceCreate(BaseModel):
    justification: str = Field(min_length=1, max_length=4000)
    expires_at: date

    @field_validator("justification")
    @classmethod
    def normalize_justification(cls, value: str) -> str:
        return _strip_required(value, "Justification")


class RiskAcceptanceDecisionRequest(BaseModel):
    decision: RiskAcceptanceDecision
    decision_note: str | None = Field(default=None, max_length=4000)

    @field_validator("decision_note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class RiskTreatmentUpdate(BaseModel):
    treatment_description: str | None = Field(default=None, min_length=1, max_length=4000)
    owner_membership_id: uuid.UUID | None = None
    target_date: date | None = None
    status: TreatmentStatus | None = None

    @field_validator("treatment_description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Treatment description")

    @model_validator(mode="after")
    def validate_update(self) -> "RiskTreatmentUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        for field_name in ("treatment_description", "owner_membership_id", "target_date", "status"):
            if field_name in fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must not be null.")
        return self
