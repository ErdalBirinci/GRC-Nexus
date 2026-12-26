"""Automation Engine API schemas."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.automations.catalog import TemplateAction, WorkflowTriggerType


class WorkflowStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class RunTrigger(StrEnum):
    MANUAL = "manual"
    INTEGRATION_SYNC = "integration_sync"
    RETRY = "retry"
    SCHEDULED = "scheduled"


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class StepStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class MembershipRef(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str


class TemplateStepRead(BaseModel):
    action: TemplateAction
    title_template: str | None
    body_template: str | None


class WorkflowTemplateRead(BaseModel):
    key: str
    name: str
    description: str
    trigger_type: WorkflowTriggerType
    integration_scope_allowed: bool
    link_path: str | None
    steps: list[TemplateStepRead]


class TemplateListResponse(BaseModel):
    items: list[WorkflowTemplateRead]


class WorkflowRead(BaseModel):
    id: uuid.UUID
    name: str
    template_key: str
    template_name: str
    description: str
    trigger_type: WorkflowTriggerType
    integration_id: uuid.UUID | None
    integration_name: str | None
    recipient: MembershipRef
    recipient_is_default: bool
    schedule_interval_minutes: int | None
    next_run_at: datetime | None
    status: WorkflowStatus
    run_count: int
    last_run_status: RunStatus | None
    last_run_at: datetime | None
    created_by: MembershipRef
    created_at: datetime
    updated_at: datetime


class WorkflowListResponse(BaseModel):
    items: list[WorkflowRead]
    total: int
    limit: int
    offset: int


def _strip_required(value: str, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field} must not be blank.")
    return normalized


class WorkflowCreate(BaseModel):
    template_key: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=150)
    trigger_type: WorkflowTriggerType | None = None
    schedule_interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    integration_id: uuid.UUID | None = None
    recipient_membership_id: uuid.UUID | None = None

    @field_validator("template_key")
    @classmethod
    def clean_template_key(cls, value: str) -> str:
        return _strip_required(value, "Template key").lower()

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _strip_required(value, "Name")

    @model_validator(mode="after")
    def validate_schedule(self) -> "WorkflowCreate":
        if self.trigger_type is WorkflowTriggerType.SCHEDULED:
            if self.schedule_interval_minutes is None:
                raise ValueError("Scheduled workflows require a schedule interval.")
        elif self.schedule_interval_minutes is not None:
            raise ValueError("Schedule interval requires the scheduled trigger type.")
        return self


class WorkflowUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    status: WorkflowStatus | None = None
    integration_id: uuid.UUID | None = None
    recipient_membership_id: uuid.UUID | None = None
    schedule_interval_minutes: int | None = Field(default=None, ge=5, le=10080)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        return _strip_required(value, "Name") if value is not None else None

    @model_validator(mode="after")
    def validate_update(self) -> "WorkflowUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in ("name", "status"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null.")
        return self


class RunStepRead(BaseModel):
    id: uuid.UUID
    step_index: int
    action: str
    status: StepStatus
    message: str | None
    started_at: datetime
    finished_at: datetime
    duration_ms: int


class AutomationRunRead(BaseModel):
    id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_name: str
    template_key: str
    trigger: RunTrigger
    status: RunStatus
    attempt: int
    retried_from_run_id: uuid.UUID | None
    trigger_payload: dict[str, object]
    steps_total: int
    steps_succeeded: int
    error_message: str | None
    duration_ms: int
    triggered_by: MembershipRef
    started_at: datetime
    finished_at: datetime | None
    steps: list[RunStepRead]


class RunListResponse(BaseModel):
    items: list[AutomationRunRead]
    total: int
    limit: int
    offset: int
