"""Liveness and readiness endpoints."""

from typing import Literal, cast

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel

from app.core.config import Settings
from app.core.database import DatabaseHealthChecker
from app.core.errors import ErrorResponse

router = APIRouter()


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str


class ReadinessChecks(BaseModel):
    database: Literal["ok", "unavailable"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks


@router.get(
    "/live",
    response_model=LivenessResponse,
    summary="Liveness check",
    description="Confirms that the API process can answer requests. Does not check the database.",
    responses={500: {"model": ErrorResponse, "description": "Unhandled server error."}},
)
async def liveness(request: Request) -> LivenessResponse:
    settings = cast(Settings, request.app.state.settings)
    return LivenessResponse(service=settings.app_name, version=settings.app_version)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness check",
    description="Checks the API and its PostgreSQL connection. Returns HTTP 503 when not ready.",
    responses={
        200: {"model": ReadinessResponse, "description": "API and database are ready."},
        503: {
            "model": ReadinessResponse,
            "description": "API is live, but the database is unavailable.",
        },
    },
)
async def readiness(request: Request, response: Response) -> ReadinessResponse:
    checker = cast(DatabaseHealthChecker, request.app.state.database_health_checker)
    if not await checker():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(
            status="not_ready",
            checks=ReadinessChecks(database="unavailable"),
        )
    return ReadinessResponse(status="ready", checks=ReadinessChecks(database="ok"))
