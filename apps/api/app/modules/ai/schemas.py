"""AI drafting API schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class AIDraftCreate(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)

    @field_validator("prompt")
    @classmethod
    def clean_prompt(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Prompt must not be blank.")
        return normalized


class AICitationRead(BaseModel):
    source_type: str
    source_id: uuid.UUID
    title: str


class AIDraftRead(BaseModel):
    id: uuid.UUID
    prompt: str
    draft_text: str
    citations: list[AICitationRead]
    provider: str
    model: str | None
    created_at: datetime
