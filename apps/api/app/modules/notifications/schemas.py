"""Schemas for in-app notifications and approval requests."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, field_validator


class ApprovalResourceType(StrEnum):
    DOCUMENT = "document"
    EVIDENCE = "evidence"
    RISK_ACCEPTANCE = "risk_acceptance"
    VENDOR = "vendor"
    ASSET = "asset"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalDecisionChoice(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


class NotificationRead(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    category: str | None
    link_path: str | None
    read_at: datetime | None
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationRead]
    unread_count: int


class NotificationReadAllResponse(BaseModel):
    marked_read: int


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class ApprovalCreate(BaseModel):
    resource_type: ApprovalResourceType
    resource_id: uuid.UUID
    title: str
    reason: str

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = _strip_required(value, "Title")
        if len(normalized) > 300:
            raise ValueError("Title must be at most 300 characters.")
        return normalized

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = _strip_required(value, "Reason")
        if len(normalized) > 4000:
            raise ValueError("Reason must be at most 4000 characters.")
        return normalized


class ApprovalDecision(BaseModel):
    decision: ApprovalDecisionChoice
    note: str

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str) -> str:
        normalized = _strip_required(value, "Decision note")
        if len(normalized) > 2000:
            raise ValueError("Decision note must be at most 2000 characters.")
        return normalized


class ApprovalRead(BaseModel):
    id: uuid.UUID
    resource_type: ApprovalResourceType
    resource_id: uuid.UUID
    title: str
    reason: str
    status: ApprovalStatus
    requested_by: MembershipRef
    decided_by: MembershipRef | None
    decision_note: str | None
    created_at: datetime
    decided_at: datetime | None


class ApprovalListResponse(BaseModel):
    items: list[ApprovalRead]
