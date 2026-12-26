"""Liveness, readiness and operational metric endpoints."""

from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import DatabaseHealthChecker, get_session
from app.core.errors import ErrorResponse
from app.core.metrics import (
    INVITATION_EMAIL_METRIC_KEYS,
    OPERATION_METRIC_KEYS,
    empty_metrics_snapshot,
    read_metrics,
)

router = APIRouter()

_PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4"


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


class OperationsMetricsResponse(BaseModel):
    integration_sync_failures_total: int
    automation_run_failures_total: int
    job_failures_total: int
    audit_shipper_failures_total: int
    remediation_escalations_total: int


class MetricsResponse(BaseModel):
    invitation_email: InvitationEmailMetricsResponse
    operations: OperationsMetricsResponse
    alerts: list[str]


def compute_metric_alerts(metrics: dict[str, dict[str, int]], settings: Settings) -> list[str]:
    values = metrics.get("invitation_email", {})
    operations = metrics.get("operations", {})
    alerts: list[str] = []
    sent_total = values.get("sent_total", 0)
    if (
        sent_total >= settings.ops_alert_min_samples
        and values.get("bounced_total", 0) / sent_total >= settings.ops_alert_bounce_rate
    ):
        alerts.append("high_bounce_rate")
    if values.get("failed_total", 0) >= settings.ops_alert_failed_threshold:
        alerts.append("repeated_delivery_failures")
    if operations.get("job_failures_total", 0) >= settings.ops_alert_failed_threshold:
        alerts.append("background_job_failures")
    if operations.get("audit_shipper_failures_total", 0) >= settings.ops_alert_failed_threshold:
        alerts.append("audit_shipping_failures")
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
    operations = snapshot.get("operations", {})
    return MetricsResponse(
        invitation_email=InvitationEmailMetricsResponse.model_validate(
            snapshot["invitation_email"]
        ),
        operations=OperationsMetricsResponse.model_validate(
            {key: operations.get(key, 0) for key in OPERATION_METRIC_KEYS}
        ),
        alerts=compute_metric_alerts(snapshot, settings),
    )


def _prometheus_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render_prometheus_metrics(
    *,
    snapshot: dict[str, dict[str, int]],
    alerts: list[str],
    service: str,
    version: str,
    database_ready: bool,
) -> str:
    """Render Prometheus text exposition with aggregate, non-personal values only."""
    lines = [
        "# HELP grc_nexus_build_info Build and running version information.",
        "# TYPE grc_nexus_build_info gauge",
        'grc_nexus_build_info{service="'
        f'{_prometheus_label(service)}",version="{_prometheus_label(version)}"'
        "} 1",
        "# HELP grc_nexus_database_ready Whether the database readiness check passed.",
        "# TYPE grc_nexus_database_ready gauge",
        f"grc_nexus_database_ready {1 if database_ready else 0}",
    ]
    values = snapshot.get("invitation_email", {})
    for key in INVITATION_EMAIL_METRIC_KEYS:
        metric_name = f"grc_nexus_invitation_email_{key}"
        lines.extend(
            [
                f"# HELP {metric_name} Durable aggregate counter for {key}.",
                f"# TYPE {metric_name} counter",
                f"{metric_name} {values.get(key, 0)}",
            ]
        )
    operations = snapshot.get("operations", {})
    for key in OPERATION_METRIC_KEYS:
        metric_name = f"grc_nexus_operations_{key}"
        lines.extend(
            [
                f"# HELP {metric_name} Durable aggregate counter for {key}.",
                f"# TYPE {metric_name} counter",
                f"{metric_name} {operations.get(key, 0)}",
            ]
        )
    if alerts:
        lines.extend(
            [
                "# HELP grc_nexus_operational_alert Active operational alert code (1=active).",
                "# TYPE grc_nexus_operational_alert gauge",
            ]
        )
        for alert in alerts:
            lines.append(f'grc_nexus_operational_alert{{alert="{_prometheus_label(alert)}"}} 1')
    return "\n".join(lines) + "\n"


@router.get(
    "/metrics/prometheus",
    response_class=Response,
    summary="Prometheus operational metrics",
    description=(
        "Prometheus text exposition of durable aggregate counters, active alert codes, "
        "database readiness and build information. Contains no tenant or personal data."
    ),
)
async def metrics_prometheus(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    settings = cast(Settings, request.app.state.settings)
    checker = cast(DatabaseHealthChecker, request.app.state.database_health_checker)
    try:
        database_ready = bool(await checker())
    except Exception:  # noqa: BLE001 - scrape endpoint must report readiness, not fail
        database_ready = False

    empty_snapshot: dict[str, dict[str, int]] = empty_metrics_snapshot()
    if database_ready:
        try:
            snapshot = await read_metrics(session)
        except SQLAlchemyError:
            database_ready = False
            snapshot = empty_snapshot
    else:
        snapshot = empty_snapshot

    payload = render_prometheus_metrics(
        snapshot=snapshot,
        alerts=compute_metric_alerts(snapshot, settings),
        service=settings.app_name,
        version=settings.app_version,
        database_ready=database_ready,
    )
    return Response(
        content=payload,
        headers={
            "Content-Type": _PROMETHEUS_CONTENT_TYPE,
            "Cache-Control": "no-store",
        },
    )
