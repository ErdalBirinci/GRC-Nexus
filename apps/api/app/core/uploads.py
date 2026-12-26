"""Shared validation for private evidence and document file uploads."""

import base64
import binascii
import json

from app.core.errors import AppError

ALLOWED_UPLOAD_CONTENT_TYPES = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "text/plain",
        "text/csv",
        "application/json",
    }
)

_ALLOWED_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
}


def normalize_upload_content_type(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in ALLOWED_UPLOAD_CONTENT_TYPES:
        raise ValueError("This file type is not allowed.")
    return normalized


def normalize_upload_filename(value: str) -> str:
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


def validate_file_content(content_type: str, data: bytes) -> None:
    if len(data) == 0:
        raise AppError(422, "validation_error", "The uploaded file is empty.")
    signatures = _ALLOWED_SIGNATURES.get(content_type)
    if signatures is not None:
        if not any(data.startswith(signature) for signature in signatures):
            raise AppError(
                422,
                "validation_error",
                "The file content does not match the declared file type.",
            )
        return
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise AppError(422, "validation_error", "The text file must use UTF-8 encoding.") from None
    if "\x00" in text:
        raise AppError(422, "validation_error", "The text file contains invalid characters.")
    if content_type == "application/json":
        try:
            json.loads(text)
        except json.JSONDecodeError:
            raise AppError(422, "validation_error", "The JSON file is not valid JSON.") from None


def decode_upload_bytes(content_base64: str, max_bytes: int) -> bytes:
    if len(content_base64) > max_bytes * 2:
        raise AppError(413, "payload_too_large", "The uploaded file is too large.")
    try:
        data = base64.b64decode(content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise AppError(422, "validation_error", "The file content is not valid base64.") from None
    if len(data) > max_bytes:
        raise AppError(413, "payload_too_large", "The uploaded file is too large.")
    return data
