"""Liveness, readiness and operational metric endpoints."""

from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import DatabaseHealthChecker, get_session
from app.core.errors import ErrorResponse
from app.core.metrics import read_metrics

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


class InvitationEmailMetricsResponse(BaseModel):
    send_total: int
    sent_total: int
    resend_total: int
    cancelled_total: int
    failed_total: int
    retry_total: int
    bounced_total: int


class MetricsResponse(BaseModel):
    invitation_email: InvitationEmailMetricsResponse
    alerts: list[str]


def compute_metric_alerts(metrics: dict[str, dict[str, int]], settings: Settings) -> list[str]:
    values = metrics["invitation_email"]
    alerts: list[str] = []
    if (
        values["sent_total"] >= settings.ops_alert_min_samples
        and values["bounced_total"] / values["sent_total"] >= settings.ops_alert_bounce_rate
    ):
        alerts.append("high_bounce_rate")
    if values["failed_total"] >= settings.ops_alert_failed_threshold:
        alerts.append("repeated_delivery_failures")
    return alerts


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


@router.get(
    "/metrics",
    response_model=MetricsResponse,
    summary="Operational metrics",
    description=(
        "Durable counters shared by all API processes plus alert codes derived from them. "
        "Counts and alerts contain no tenant, recipient or token data."
    ),
    responses={500: {"model": ErrorResponse, "description": "Unhandled server error."}},
)
async def metrics(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MetricsResponse:
    settings = cast(Settings, request.app.state.settings)
    snapshot = await read_metrics(session)
    return MetricsResponse(
        invitation_email=InvitationEmailMetricsResponse.model_validate(
            snapshot["invitation_email"]
        ),
        alerts=compute_metric_alerts(snapshot, settings),
    )
