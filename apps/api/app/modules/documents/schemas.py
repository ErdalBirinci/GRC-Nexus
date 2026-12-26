"""Phase 4 controlled document register API schemas."""

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.review_state import ReviewState
from app.core.uploads import normalize_upload_content_type, normalize_upload_filename

_DOCUMENT_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$")
_VERSION_LABEL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$")

DocumentType = Literal["policy", "procedure", "standard", "guideline", "plan", "record", "other"]
DocumentStatus = Literal["draft", "in_review", "approved", "rejected", "retired"]
ApprovalStatus = Literal["pending", "approved", "rejected"]
ScanStatus = Literal["not_scanned", "clean", "infected", "scan_failed"]


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


class DocumentVersionRead(BaseModel):
    id: uuid.UUID
    version_label: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    scan_status: ScanStatus
    uploaded_by_membership_id: uuid.UUID
    uploaded_by_display_name: str
    uploaded_at: datetime
    approval_status: ApprovalStatus
    approved_by_membership_id: uuid.UUID | None
    approver_display_name: str | None
    approved_at: datetime | None
    approval_note: str | None
    change_summary: str | None


class DocumentRead(BaseModel):
    id: uuid.UUID
    document_code: str
    title: str
    description: str | None
    document_type: DocumentType
    owner_membership_id: uuid.UUID
    owner_display_name: str
    status: DocumentStatus
    review_due_on: date | None
    review_state: ReviewState
    versions: list[DocumentVersionRead]
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentRead]


class DocumentCreate(BaseModel):
    document_code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    document_type: DocumentType = "policy"
    owner_membership_id: uuid.UUID | None = None
    review_due_on: date | None = None

    @field_validator("document_code")
    @classmethod
    def normalize_document_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _DOCUMENT_CODE_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Document code must contain 2-40 letters, digits, dots, underscores or hyphens."
            )
        return normalized

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Title must not be blank.")
        return normalized

    @field_validator("description")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class DocumentVersionCreate(BaseModel):
    version_label: str = Field(min_length=1, max_length=30)
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=100)
    content_base64: str = Field(min_length=1)
    change_summary: str | None = Field(default=None, max_length=500)

    @field_validator("version_label")
    @classmethod
    def normalize_version_label(cls, value: str) -> str:
        normalized = value.strip()
        if not _VERSION_LABEL_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Version label must contain up to 30 letters, digits, dots, underscores or hyphens."
            )
        return normalized

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        return normalize_upload_filename(value)

    @field_validator("content_type")
    @classmethod
    def validate_content_type(cls, value: str) -> str:
        return normalize_upload_content_type(value)

    @field_validator("change_summary")
    @classmethod
    def clean_change_summary(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class DocumentDecisionCreate(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        return _strip_optional(value)
