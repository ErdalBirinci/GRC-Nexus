"""Organization API schemas."""

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

_LOCALE_PATTERN = r"^[a-z]{2}(-[A-Z]{2})?$"


class OrganizationRead(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    timezone: str
    default_locale: str
    created_at: datetime
    updated_at: datetime


class OrganizationListItem(OrganizationRead):
    membership_id: uuid.UUID


class OrganizationListResponse(BaseModel):
    items: list[OrganizationListItem]


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    default_locale: str | None = Field(default=None, pattern=_LOCALE_PATTERN)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Organization name must not be blank.")
        return normalized

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown timezone.") from exc
        return value

    @model_validator(mode="after")
    def require_change(self) -> "OrganizationUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Update fields must not be null.")
        return self
