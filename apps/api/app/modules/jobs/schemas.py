"""Durable job queue API schemas."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel


class JobType(StrEnum):
    INTEGRATION_SYNC = "integration_sync"
    AUTOMATION_WORKFLOW = "automation_workflow"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class JobRead(BaseModel):
    id: uuid.UUID
    job_type: JobType
    status: JobStatus
    attempts: int
    max_attempts: int
    available_at: datetime
    locked_at: datetime | None
    last_error: str | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobListResponse(BaseModel):
    items: list[JobRead]
    total: int
    limit: int
    offset: int
