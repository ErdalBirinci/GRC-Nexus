"""Asset register API schemas."""

import re
import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

_ASSET_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


class AssetType(StrEnum):
    APPLICATION = "application"
    INFRASTRUCTURE = "infrastructure"
    DATA = "data"
    SERVICE = "service"
    PEOPLE = "people"
    FACILITY = "facility"
    OTHER = "other"


class AssetCriticality(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AssetStatus(StrEnum):
    ACTIVE = "active"
    RETIRED = "retired"


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


class AssetOwnerRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class AssetRead(BaseModel):
    id: uuid.UUID
    asset_code: str
    name: str
    description: str | None
    asset_type: AssetType
    criticality: AssetCriticality
    status: AssetStatus
    owner: AssetOwnerRef | None
    created_at: datetime
    updated_at: datetime


class AssetListResponse(BaseModel):
    items: list[AssetRead]
    total: int
    page: int
    page_size: int


class AssetCreate(BaseModel):
    asset_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    asset_type: AssetType = AssetType.OTHER
    criticality: AssetCriticality = AssetCriticality.MEDIUM
    status: AssetStatus = AssetStatus.ACTIVE
    owner_membership_id: uuid.UUID | None = None

    @field_validator("asset_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = _strip_required(value, "Asset code").upper()
        if not _ASSET_CODE_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Asset code must contain 2-64 letters, digits, dots, underscores or hyphens."
            )
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return _strip_required(value, "Name")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class AssetUpdate(BaseModel):
    asset_code: str | None = Field(default=None, min_length=2, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    asset_type: AssetType | None = None
    criticality: AssetCriticality | None = None
    status: AssetStatus | None = None
    owner_membership_id: uuid.UUID | None = None

    @field_validator("asset_code")
    @classmethod
    def normalize_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = _strip_required(value, "Asset code").upper()
        if not _ASSET_CODE_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Asset code must contain 2-64 letters, digits, dots, underscores or hyphens."
            )
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value, "Name")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_update(self) -> "AssetUpdate":
        fields = self.model_fields_set
        if not fields:
            raise ValueError("Provide at least one field to update.")
        for field_name in ("asset_code", "name", "asset_type", "criticality", "status"):
            if field_name in fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must not be null.")
        return self
