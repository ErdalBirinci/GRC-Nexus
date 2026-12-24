"""Audit event API schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class AuditEventRead(BaseModel):
    id: uuid.UUID
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    actor_membership_id: uuid.UUID | None
    occurred_at: datetime
    request_id: str | None
    safe_metadata: dict[str, object]


class AuditEventListResponse(BaseModel):
    items: list[AuditEventRead]
    limit: int
    offset: int
