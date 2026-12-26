"""Remediation SLA API schemas."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel


class EscalationSourceType(StrEnum):
    ACTION = "action"
    DSR = "dsr"
    DPIA_REVIEW = "dpia_review"
    PROCESSING_ACTIVITY_REVIEW = "processing_activity_review"
    VENDOR_REVIEW = "vendor_review"


class EscalationSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class EscalationStatus(StrEnum):
    OPEN = "open"
    NOTIFIED = "notified"
    RESOLVED = "resolved"


class EscalationRead(BaseModel):
    id: uuid.UUID
    source_type: EscalationSourceType
    source_id: uuid.UUID
    source_reference: str
    title: str
    due_on: date
    days_overdue: int
    owner_membership_id: uuid.UUID | None
    owner_display_name: str | None
    severity: EscalationSeverity
    status: EscalationStatus
    notified_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EscalationListResponse(BaseModel):
    items: list[EscalationRead]
    total: int


class EscalationUpdate(BaseModel):
    status: EscalationStatus
