"""Structured JSON logging with request correlation."""

import json
import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_LOG_FIELDS = (
    "event",
    "method",
    "path",
    "status_code",
    "duration_ms",
    "error_type",
    "error_code",
    "traceback",
    "audit_event_id",
    "audit_action",
    "audit_organization_id",
    "audit_actor_user_id",
    "audit_actor_membership_id",
    "audit_target_type",
    "audit_target_id",
    "audit_outcome",
    "audit_request_id",
)


def safe_traceback(exc: BaseException) -> str:
    """Return file, line and function names only. Omit source text and exception values."""

    frames = traceback.extract_tb(exc.__traceback__)
    return "".join(
        f'File "{frame.filename}", line {frame.lineno}, in {frame.name}\n' for frame in frames
    )


class JsonFormatter(logging.Formatter):
    """Format log records as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }

        request_id = getattr(record, "request_id", None) or request_id_var.get()
        if request_id:
            payload["request_id"] = request_id

        for field in _LOG_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value

        return json.dumps(payload, ensure_ascii=False, default=str)


class _JsonStreamHandler(logging.StreamHandler):  # type: ignore[type-arg]
    is_grc_nexus_json_handler = True


def configure_logging(level: str) -> None:
    """Install one JSON handler on the root logger without removing test handlers."""

    handler = _JsonStreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "is_grc_nexus_json_handler", False):
            root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level.upper())

    for logger_name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    # The request middleware emits the single structured access log.
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
    access_logger.disabled = True
