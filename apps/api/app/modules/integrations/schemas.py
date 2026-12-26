"""Integration Hub API schemas."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.integrations.catalog import ConnectorAuthType, ConnectorCategory


class IntegrationStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class IntegrationTestStatus(StrEnum):
    NEVER = "never"
    PASSED = "passed"
    FAILED = "failed"
    SIMULATED = "simulated"


class IntegrationSyncStatus(StrEnum):
    NEVER = "never"
    COMPLETED = "completed"
    FAILED = "failed"


class ConnectorFieldRead(BaseModel):
    key: str
    label: str
    required: bool
    secret: bool
    placeholder: str | None


class ConnectorRead(BaseModel):
    key: str
    name: str
    category: ConnectorCategory
    description: str
    auth_type: ConnectorAuthType
    scopes: list[str]
    capabilities: list[str]
    implementation: str
    simulated: bool
    docs_url: str | None
    config_fields: list[ConnectorFieldRead]
    credential_fields: list[ConnectorFieldRead]
    simulated_entity: str | None
    simulated_record_count: int


class ConnectorListResponse(BaseModel):
    items: list[ConnectorRead]
    categories: list[ConnectorCategory]


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class IntegrationRead(BaseModel):
    id: uuid.UUID
    connector_key: str
    connector_name: str
    category: ConnectorCategory
    implementation: str
    simulated: bool
    name: str
    description: str | None
    status: IntegrationStatus
    config: dict[str, str]
    has_credentials: bool
    configured_credential_fields: list[str]
    last_test_status: IntegrationTestStatus
    last_test_at: datetime | None
    last_test_message: str | None
    last_sync_status: IntegrationSyncStatus
    last_sync_at: datetime | None
    sync_interval_minutes: int | None
    next_sync_at: datetime | None
    oauth_authorized: bool
    oauth_authorized_at: datetime | None
    sync_count: int
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class OAuthAuthorizeRead(BaseModel):
    authorization_url: str
    expires_at: datetime


class IntegrationListResponse(BaseModel):
    items: list[IntegrationRead]
    total: int
    limit: int
    offset: int


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


class IntegrationCreate(BaseModel):
    connector_key: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    config: dict[str, str] = Field(default_factory=dict)
    credentials: dict[str, str] = Field(default_factory=dict)
    sync_interval_minutes: int | None = Field(default=None, ge=5, le=10080)

    @field_validator("connector_key")
    @classmethod
    def clean_connector_key(cls, value: str) -> str:
        return _strip_required(value, "Connector key").lower()

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _strip_required(value, "Name")

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("config", "credentials")
    @classmethod
    def limit_fields(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 20:
            raise ValueError("Too many fields.")
        for key in value:
            if len(key) > 64:
                raise ValueError("Field name is too long.")
        return value


class IntegrationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    status: IntegrationStatus | None = None
    config: dict[str, str] | None = None
    credentials: dict[str, str] | None = None
    sync_interval_minutes: int | None = Field(default=None, ge=5, le=10080)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        return _strip_required(value, "Name") if value is not None else None

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("config", "credentials")
    @classmethod
    def limit_fields(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        if len(value) > 20:
            raise ValueError("Too many fields.")
        for key in value:
            if len(key) > 64:
                raise ValueError("Field name is too long.")
        return value

    @model_validator(mode="after")
    def validate_update(self) -> "IntegrationUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in ("name", "status", "config", "credentials"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self


class IntegrationTestRead(BaseModel):
    integration_id: uuid.UUID
    mode: str
    outcome: str
    verified: bool
    http_status: int | None
    duration_ms: int
    message: str
    tested_at: datetime


class IntegrationSyncRead(BaseModel):
    id: uuid.UUID
    integration_id: uuid.UUID
    trigger: str
    mode: str
    status: str
    records_fetched: int
    duration_ms: int
    error_message: str | None
    summary: dict[str, object]
    started_at: datetime
    finished_at: datetime
    triggered_by: MembershipRef


class IntegrationSyncListResponse(BaseModel):
    items: list[IntegrationSyncRead]
    total: int
    limit: int
    offset: int
