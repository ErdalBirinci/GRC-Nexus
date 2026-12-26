"""API schemas for the upload quarantine register."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

QuarantineStatus = Literal["quarantined", "purged"]
QuarantineStatusFilter = Literal["quarantined", "purged", "all"]
QuarantineSourceType = Literal["evidence", "document"]


class QuarantineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_type: QuarantineSourceType
    source_id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    signature: str | None
    status: QuarantineStatus
    uploaded_by_membership_id: uuid.UUID
    created_at: datetime
    purged_at: datetime | None
    purged_by_membership_id: uuid.UUID | None


class QuarantineListResponse(BaseModel):
    items: list[QuarantineRead]
