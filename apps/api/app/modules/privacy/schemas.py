"""Privacy operations API schemas."""

import re
import uuid
from datetime import UTC, date, datetime, timedelta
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


class BreachStatus(StrEnum):
    IDENTIFIED = "identified"
    ASSESSING = "assessing"
    NOTIFIED = "notified"
    CLOSED = "closed"


class TransferMechanism(StrEnum):
    ADEQUACY = "adequacy"
    SCC = "scc"
    BCR = "bcr"
    DEROGATION = "derogation"
    OTHER = "other"


class TransferStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    RETIRED = "retired"


class ConsentLawfulBasis(StrEnum):
    CONSENT = "consent"
    LEGITIMATE_INTERESTS = "legitimate_interests"


class ConsentStatus(StrEnum):
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"
    EXPIRED = "expired"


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


def compute_dsr_due_date(received_at: date, due_days: int = 30) -> date:
    """Return the response deadline. The default baseline is 30 days."""

    return received_at + timedelta(days=due_days)


def _aware_datetime(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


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
    due_days: int = Field(default=30, ge=7, le=90)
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


class PrivacyBreachRead(BaseModel):
    id: uuid.UUID
    breach_code: str
    title: str
    description: str
    discovered_at: datetime
    occurred_at: datetime | None
    risk_level: PrivacyRiskRating
    status: BreachStatus
    supervisory_notification_required: bool
    supervisory_notified_at: datetime | None
    notification_due_at: datetime | None
    individuals_notified_at: datetime | None
    affected_data_categories: str
    affected_individuals_estimate: int | None
    root_cause: str | None
    remediation_summary: str | None
    owner: MembershipRef | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class PrivacyBreachListResponse(BaseModel):
    items: list[PrivacyBreachRead]
    total: int
    limit: int
    offset: int


class PrivacyBreachCreate(BaseModel):
    breach_code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=8000)
    discovered_at: datetime
    occurred_at: datetime | None = None
    risk_level: PrivacyRiskRating
    status: BreachStatus = BreachStatus.IDENTIFIED
    supervisory_notification_required: bool = False
    supervisory_notified_at: datetime | None = None
    notification_due_at: datetime | None = None
    individuals_notified_at: datetime | None = None
    affected_data_categories: str = Field(min_length=1, max_length=2000)
    affected_individuals_estimate: int | None = Field(default=None, ge=0, le=1_000_000_000)
    root_cause: str | None = Field(default=None, max_length=6000)
    remediation_summary: str | None = Field(default=None, max_length=6000)
    owner_membership_id: uuid.UUID | None = None

    @field_validator("breach_code")
    @classmethod
    def clean_code(cls, value: str) -> str:
        return _clean_code(value, "Breach code")

    @field_validator("title", "description", "affected_data_categories")
    @classmethod
    def clean_required(cls, value: str) -> str:
        return _strip_required(value, "Field")

    @field_validator("root_cause", "remediation_summary")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator(
        "discovered_at",
        "occurred_at",
        "supervisory_notified_at",
        "notification_due_at",
        "individuals_notified_at",
    )
    @classmethod
    def clean_datetimes(cls, value: datetime | None) -> datetime | None:
        return _aware_datetime(value) if value is not None else None

    @model_validator(mode="after")
    def validate_breach(self) -> "PrivacyBreachCreate":
        _validate_breach_dates(
            discovered_at=self.discovered_at,
            occurred_at=self.occurred_at,
            notification_due_at=self.notification_due_at,
            supervisory_notification_required=self.supervisory_notification_required,
            supervisory_notified_at=self.supervisory_notified_at,
        )
        return self


class PrivacyBreachUpdate(BaseModel):
    breach_code: str | None = Field(default=None, min_length=2, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=8000)
    discovered_at: datetime | None = None
    occurred_at: datetime | None = None
    risk_level: PrivacyRiskRating | None = None
    status: BreachStatus | None = None
    supervisory_notification_required: bool | None = None
    supervisory_notified_at: datetime | None = None
    notification_due_at: datetime | None = None
    individuals_notified_at: datetime | None = None
    affected_data_categories: str | None = Field(default=None, min_length=1, max_length=2000)
    affected_individuals_estimate: int | None = Field(default=None, ge=0, le=1_000_000_000)
    root_cause: str | None = Field(default=None, max_length=6000)
    remediation_summary: str | None = Field(default=None, max_length=6000)
    owner_membership_id: uuid.UUID | None = None

    @field_validator("breach_code")
    @classmethod
    def clean_code(cls, value: str | None) -> str | None:
        return _clean_code(value, "Breach code") if value is not None else None

    @field_validator("title", "description", "affected_data_categories")
    @classmethod
    def clean_required(cls, value: str | None) -> str | None:
        return _strip_required(value, "Field") if value is not None else None

    @field_validator("root_cause", "remediation_summary")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator(
        "discovered_at",
        "occurred_at",
        "supervisory_notified_at",
        "notification_due_at",
        "individuals_notified_at",
    )
    @classmethod
    def clean_datetimes(cls, value: datetime | None) -> datetime | None:
        return _aware_datetime(value) if value is not None else None

    @model_validator(mode="after")
    def validate_update(self) -> "PrivacyBreachUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "breach_code",
            "title",
            "description",
            "discovered_at",
            "risk_level",
            "status",
            "supervisory_notification_required",
            "affected_data_categories",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        if (
            "occurred_at" in self.model_fields_set
            and self.occurred_at is not None
            and self.discovered_at is not None
            and self.occurred_at > self.discovered_at
        ):
            raise ValueError("Occurred date must not be after the discovered date.")
        return self


def _validate_breach_dates(
    *,
    discovered_at: datetime,
    occurred_at: datetime | None,
    notification_due_at: datetime | None,
    supervisory_notification_required: bool,
    supervisory_notified_at: datetime | None,
) -> None:
    if occurred_at is not None and occurred_at > discovered_at:
        raise ValueError("Occurred date must not be after the discovered date.")
    if notification_due_at is not None and notification_due_at < discovered_at:
        raise ValueError("Notification due date must not be before the discovered date.")
    if supervisory_notified_at is not None and not supervisory_notification_required:
        raise ValueError("A supervisory notification date requires notification to be required.")


class PrivacyTransferRead(BaseModel):
    id: uuid.UUID
    transfer_code: str
    recipient_name: str
    recipient_country: str
    mechanism: TransferMechanism
    tia_summary: str | None
    safeguard_reference: str | None
    processing_activity_id: uuid.UUID | None
    activity_code: str | None
    activity_name: str | None
    status: TransferStatus
    review_at: date | None
    owner: MembershipRef | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class PrivacyTransferListResponse(BaseModel):
    items: list[PrivacyTransferRead]
    total: int
    limit: int
    offset: int


class PrivacyTransferCreate(BaseModel):
    transfer_code: str = Field(min_length=2, max_length=64)
    recipient_name: str = Field(min_length=1, max_length=200)
    recipient_country: str = Field(min_length=2, max_length=100)
    mechanism: TransferMechanism
    tia_summary: str | None = Field(default=None, max_length=8000)
    safeguard_reference: str | None = Field(default=None, max_length=500)
    processing_activity_id: uuid.UUID | None = None
    status: TransferStatus = TransferStatus.DRAFT
    review_at: date | None = None
    owner_membership_id: uuid.UUID | None = None

    @field_validator("transfer_code")
    @classmethod
    def clean_code(cls, value: str) -> str:
        return _clean_code(value, "Transfer code")

    @field_validator("recipient_name", "recipient_country")
    @classmethod
    def clean_required(cls, value: str) -> str:
        return _strip_required(value, "Field")

    @field_validator("tia_summary", "safeguard_reference")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class PrivacyTransferUpdate(BaseModel):
    transfer_code: str | None = Field(default=None, min_length=2, max_length=64)
    recipient_name: str | None = Field(default=None, min_length=1, max_length=200)
    recipient_country: str | None = Field(default=None, min_length=2, max_length=100)
    mechanism: TransferMechanism | None = None
    tia_summary: str | None = Field(default=None, max_length=8000)
    safeguard_reference: str | None = Field(default=None, max_length=500)
    processing_activity_id: uuid.UUID | None = None
    status: TransferStatus | None = None
    review_at: date | None = None
    owner_membership_id: uuid.UUID | None = None

    @field_validator("transfer_code")
    @classmethod
    def clean_code(cls, value: str | None) -> str | None:
        return _clean_code(value, "Transfer code") if value is not None else None

    @field_validator("recipient_name", "recipient_country")
    @classmethod
    def clean_required(cls, value: str | None) -> str | None:
        return _strip_required(value, "Field") if value is not None else None

    @field_validator("tia_summary", "safeguard_reference")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "PrivacyTransferUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "transfer_code",
            "recipient_name",
            "recipient_country",
            "mechanism",
            "status",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self


class PrivacyConsentRead(BaseModel):
    id: uuid.UUID
    consent_code: str
    subject_reference: str
    purpose: str
    lawful_basis: ConsentLawfulBasis
    processing_activity_id: uuid.UUID | None
    activity_code: str | None
    activity_name: str | None
    status: ConsentStatus
    granted_at: date
    withdrawn_at: date | None
    expires_at: date | None
    evidence_reference: str | None
    notes: str | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class PrivacyConsentListResponse(BaseModel):
    items: list[PrivacyConsentRead]
    total: int
    limit: int
    offset: int


class PrivacyConsentCreate(BaseModel):
    consent_code: str = Field(min_length=2, max_length=64)
    subject_reference: str = Field(min_length=1, max_length=120)
    purpose: str = Field(min_length=1, max_length=2000)
    lawful_basis: ConsentLawfulBasis
    processing_activity_id: uuid.UUID | None = None
    status: ConsentStatus = ConsentStatus.ACTIVE
    granted_at: date
    withdrawn_at: date | None = None
    expires_at: date | None = None
    evidence_reference: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("consent_code")
    @classmethod
    def clean_code(cls, value: str) -> str:
        return _clean_code(value, "Consent code")

    @field_validator("subject_reference", "purpose")
    @classmethod
    def clean_required(cls, value: str) -> str:
        return _strip_required(value, "Field")

    @field_validator("evidence_reference", "notes")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_consent(self) -> "PrivacyConsentCreate":
        if self.withdrawn_at is not None and self.withdrawn_at < self.granted_at:
            raise ValueError("Withdrawn date must not be before the granted date.")
        if self.expires_at is not None and self.expires_at < self.granted_at:
            raise ValueError("Expiry date must not be before the granted date.")
        if self.status == ConsentStatus.WITHDRAWN and self.withdrawn_at is None:
            raise ValueError("A withdrawal date is required when status is withdrawn.")
        if self.status != ConsentStatus.WITHDRAWN and self.withdrawn_at is not None:
            raise ValueError("A withdrawal date requires withdrawn status.")
        return self


class PrivacyConsentUpdate(BaseModel):
    consent_code: str | None = Field(default=None, min_length=2, max_length=64)
    subject_reference: str | None = Field(default=None, min_length=1, max_length=120)
    purpose: str | None = Field(default=None, min_length=1, max_length=2000)
    lawful_basis: ConsentLawfulBasis | None = None
    processing_activity_id: uuid.UUID | None = None
    status: ConsentStatus | None = None
    granted_at: date | None = None
    withdrawn_at: date | None = None
    expires_at: date | None = None
    evidence_reference: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("consent_code")
    @classmethod
    def clean_code(cls, value: str | None) -> str | None:
        return _clean_code(value, "Consent code") if value is not None else None

    @field_validator("subject_reference", "purpose")
    @classmethod
    def clean_required(cls, value: str | None) -> str | None:
        return _strip_required(value, "Field") if value is not None else None

    @field_validator("evidence_reference", "notes")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "PrivacyConsentUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "consent_code",
            "subject_reference",
            "purpose",
            "lawful_basis",
            "status",
            "granted_at",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self
