"""Identity, membership and role API schemas."""

import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.permissions import PermissionCode


class MembershipStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class InvitationStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"
    EXPIRED = "expired"


class InvitationEmailDeliveryStatus(StrEnum):
    QUEUED = "queued"
    SENDING = "sending"
    RETRYING = "retrying"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NOT_QUEUED = "not_queued"


class EmailBounceType(StrEnum):
    HARD = "hard"
    SOFT = "soft"


_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_invitation_email(value: str) -> str:
    normalized = value.strip().lower()
    if (
        len(normalized) > 320
        or not _EMAIL_PATTERN.fullmatch(normalized)
        or any(ord(character) < 32 for character in normalized)
    ):
        raise ValueError("A valid email address is required.")
    return normalized


class RoleRef(BaseModel):
    id: uuid.UUID
    name: str


class RoleRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    scope_type: str
    permissions: list[str]


class RoleListResponse(BaseModel):
    items: list[RoleRead]


class PermissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    description: str


class PermissionListResponse(BaseModel):
    items: list[PermissionRead]


class CurrentPermissionsResponse(BaseModel):
    items: list[str]


def _clean_name(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        raise ValueError("Role name must not be blank.")
    return normalized


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    permission_codes: list[PermissionCode] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = _clean_name(value)
        if normalized is None:
            raise ValueError("Role name must not be blank.")
        return normalized

    @field_validator("permission_codes")
    @classmethod
    def unique_permission_codes(cls, value: list[PermissionCode]) -> list[PermissionCode]:
        return list(dict.fromkeys(value))


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    permission_codes: list[PermissionCode] | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        return _clean_name(value)

    @field_validator("permission_codes")
    @classmethod
    def unique_permission_codes(
        cls, value: list[PermissionCode] | None
    ) -> list[PermissionCode] | None:
        return list(dict.fromkeys(value)) if value is not None else None

    @model_validator(mode="after")
    def require_valid_update(self) -> "RoleUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        if "name" in fields and self.name is None:
            raise ValueError("Role name must not be null.")
        if "permission_codes" in fields and self.permission_codes is None:
            raise ValueError("Permission codes must not be null.")
        return self


class MembershipRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    user_status: str
    status: str
    joined_at: datetime
    roles: list[RoleRef]


class MembershipListResponse(BaseModel):
    items: list[MembershipRead]


class SessionUserRead(BaseModel):
    id: uuid.UUID
    subject: str
    email: str
    display_name: str


class SessionRead(BaseModel):
    user: SessionUserRead
    csrf_token: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime


class LogoutRead(BaseModel):
    status: Literal["logged_out"] = "logged_out"
    redirect_url: str


class InvitationLoginStart(BaseModel):
    token: str = Field(min_length=16, max_length=512)

    @field_validator("token")
    @classmethod
    def normalize_token(cls, value: str) -> str:
        normalized = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,512}", normalized):
            raise ValueError("Invalid invitation token.")
        return normalized


class InvitationLoginStartRead(BaseModel):
    authorization_url: str


class MembershipStatusUpdate(BaseModel):
    status: MembershipStatus


class MembershipRolesUpdate(BaseModel):
    role_ids: list[uuid.UUID]

    @field_validator("role_ids")
    @classmethod
    def unique_role_ids(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return list(dict.fromkeys(value))


class InvitationCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role_id: uuid.UUID

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return normalize_invitation_email(value)


class InvitationEmailDeliveryRead(BaseModel):
    status: InvitationEmailDeliveryStatus
    attempts: int
    last_error_code: str | None
    next_attempt_at: datetime | None
    sent_at: datetime | None


class InvitationRead(BaseModel):
    id: uuid.UUID
    email: str
    role: RoleRef
    status: InvitationStatus
    email_delivery: InvitationEmailDeliveryRead
    invited_by_membership_id: uuid.UUID
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime


class InvitationListResponse(BaseModel):
    items: list[InvitationRead]


class EmailBounceCreate(BaseModel):
    organization_id: uuid.UUID
    invitation_id: uuid.UUID
    recipient: str = Field(min_length=3, max_length=320)
    bounce_type: EmailBounceType
    reason_code: str | None = Field(default=None, max_length=64)
    event_id: str | None = Field(default=None, max_length=128)

    @field_validator("recipient")
    @classmethod
    def normalize_recipient(cls, value: str) -> str:
        return normalize_invitation_email(value)

    @field_validator("event_id")
    @classmethod
    def normalize_event_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            return None
        if not re.fullmatch(r"[A-Za-z0-9<][A-Za-z0-9@._:<>-]{0,127}", normalized):
            raise ValueError("event_id must be a short safe identifier.")
        return normalized

    @field_validator("reason_code")
    @classmethod
    def normalize_reason_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not normalized:
            return None
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", normalized):
            raise ValueError("reason_code must be a short safe code.")
        return normalized


class FailedEmailAddressRead(BaseModel):
    id: uuid.UUID
    email: str
    bounce_type: EmailBounceType
    suppressed: bool
    reason_code: str | None
    bounce_count: int
    first_bounced_at: datetime
    last_bounced_at: datetime
    suppression_cleared_at: datetime | None
    suppression_cleared_by_display_name: str | None


class FailedEmailAddressListResponse(BaseModel):
    items: list[FailedEmailAddressRead]
