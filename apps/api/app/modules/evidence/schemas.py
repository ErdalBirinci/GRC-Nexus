"""Phase 4 evidence API schemas."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

EvidenceStatus = Literal["draft", "submitted", "reviewed", "rejected", "expired", "archived"]
ALLOWED_EVIDENCE_CONTENT_TYPES = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "text/plain",
        "text/csv",
        "application/json",
    }
)


class EvidenceVersionRead(BaseModel):
    id: uuid.UUID
    version_number: int
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_by_membership_id: uuid.UUID
    uploaded_at: datetime


class EvidenceRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    source: str | None
    collected_on: date | None
    review_due_on: date | None
    status: EvidenceStatus
    owner_membership_id: uuid.UUID
    owner_display_name: str
    control_id: uuid.UUID | None
    control_code: str | None
    requirement_id: uuid.UUID | None
    requirement_code: str | None
    reviewed_by_membership_id: uuid.UUID | None
    reviewer_display_name: str | None
    reviewed_at: datetime | None
    review_note: str | None
    versions: list[EvidenceVersionRead]
    created_at: datetime
    updated_at: datetime


class EvidenceListResponse(BaseModel):
    items: list[EvidenceRead]


class EvidenceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    source: str | None = Field(default=None, max_length=200)
    collected_on: date | None = None
    review_due_on: date | None = None
    owner_membership_id: uuid.UUID | None = None
    control_id: uuid.UUID | None = None
    requirement_id: uuid.UUID | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Title must not be blank.")
        return normalized

    @field_validator("description", "source")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @model_validator(mode="after")
    def validate_dates(self) -> "EvidenceCreate":
        if (
            self.collected_on is not None
            and self.review_due_on is not None
            and self.review_due_on < self.collected_on
        ):
            raise ValueError("Review due date must not be before the collection date.")
        return self


class EvidenceVersionCreate(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=100)
    content_base64: str = Field(min_length=1)

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or normalized in {".", ".."}
            or "/" in normalized
            or "\\" in normalized
            or any(ord(character) < 32 or ord(character) == 127 for character in normalized)
        ):
            raise ValueError("Filename must be a single safe file name.")
        return normalized

    @field_validator("content_type")
    @classmethod
    def validate_content_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ALLOWED_EVIDENCE_CONTENT_TYPES:
            raise ValueError("This file type is not allowed for evidence.")
        return normalized


class EvidenceReviewCreate(BaseModel):
    decision: Literal["reviewed", "rejected"]
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None
