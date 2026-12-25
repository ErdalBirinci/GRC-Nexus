"""Consistent API error responses that do not expose internal details."""

import logging
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class ErrorDetail(BaseModel):
    loc: list[str]
    message: str
    type: str


class ErrorPayload(BaseModel):
    code: str
    message: str
    request_id: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    error: ErrorPayload


class AppError(Exception):
    """Expected application error with a safe client message."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: list[dict[str, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


def request_id_from(request: Request) -> str:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) and value else "unknown"


def build_error_payload(
    code: str,
    message: str,
    request_id: str,
    details: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message, "request_id": request_id}
    if details:
        error["details"] = details
    return {"error": error}


def error_json_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=build_error_payload(code, message, request_id_from(request), details),
        headers=headers,
    )


async def app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    error = cast(AppError, exc)
    if error.status_code >= 500:
        logger.error(
            "Application error",
            extra={"event": "request.error", "error_code": error.code},
        )
    return error_json_response(
        request,
        status_code=error.status_code,
        code=error.code,
        message=error.message,
        details=error.details,
        headers=error.headers,
    )


async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    validation = cast(RequestValidationError, exc)

    details: list[dict[str, str]] = []
    for raw in validation.errors():
        location = ".".join(str(part) for part in raw.get("loc", ()))
        message = raw.get("msg", "Invalid value.")
        error_type = raw.get("type", "value_error")
        details.append(
            {
                "loc": location,
                "message": str(message),
                "type": str(error_type),
            }
        )

    return error_json_response(
        request,
        status_code=422,
        code="validation_error",
        message="Request validation failed.",
        details=details,
    )


_HTTP_ERRORS: dict[int, tuple[str, str]] = {
    400: ("bad_request", "The request is not valid."),
    401: ("authentication_required", "Authentication is required."),
    403: ("forbidden", "You do not have permission to perform this action."),
    404: ("not_found", "The requested resource was not found."),
    405: ("method_not_allowed", "The request method is not allowed."),
    409: ("conflict", "The request conflicts with the current state of the resource."),
    413: ("payload_too_large", "The request is too large."),
    429: ("rate_limited", "Too many requests. Try again later."),
}


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    http_error = cast(StarletteHTTPException, exc)
    status_code = http_error.status_code
    if status_code >= 500:
        code, message = "internal_error", "An unexpected error occurred."
    elif status_code in _HTTP_ERRORS:
        code, message = _HTTP_ERRORS[status_code]
    else:
        code = "http_error"
        message = (
            http_error.detail
            if isinstance(http_error.detail, str)
            else "The request could not be completed."
        )

    return error_json_response(
        request,
        status_code=status_code,
        code=code,
        message=message,
        headers=dict(http_error.headers) if http_error.headers else None,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
