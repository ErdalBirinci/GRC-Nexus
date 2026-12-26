"""Phase 6 executive dashboard and reporting API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.database import get_session
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.reporting import dashboard, drilldown, exports, metric_definitions, schedules
from app.modules.reporting.pdf import render_dashboard_pdf
from app.modules.reporting.schemas import (
    DashboardRead,
    DrilldownRead,
    MetricDefinitionListResponse,
    ReportCategory,
    ReportExportName,
    ReportScheduleCreate,
    ReportScheduleListResponse,
    ReportScheduleRead,
    ReportScheduleUpdate,
)

router = APIRouter(prefix="/organizations/{organization_id}/reports", tags=["reporting"])


@router.get("/dashboard", response_model=DashboardRead)
async def get_dashboard(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    window_days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> DashboardRead:
    return await dashboard.get_dashboard(session, context, window_days=window_days)


@router.get("/dashboard/export.pdf")
async def export_dashboard_pdf(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    window_days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> Response:
    context.require(PermissionCode.REPORT_READ)
    context.require(PermissionCode.REPORT_EXPORT)
    dashboard_data = await dashboard.get_dashboard(session, context, window_days=window_days)
    pdf_content = render_dashboard_pdf(
        dashboard_data,
        organization_name=context.organization_name,
        generated_by=context.user.display_name,
    )
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.REPORT_EXPORTED,
        entity_type="report",
        entity_id=None,
        metadata={
            "report": "dashboard",
            "report_format": "pdf",
            "row_count": len(dashboard_data.overdue_items) + len(dashboard_data.upcoming_items),
        },
    )
    await session.commit()
    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                'attachment; filename="grc-nexus-dashboard-synthetic-demo.pdf"'
            ),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Data-Classification": "synthetic-demo",
        },
    )


@router.get("/drilldown", response_model=DrilldownRead)
async def get_drilldown(
    category: ReportCategory,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    filter: str = "all",
    window_days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> DrilldownRead:
    return await drilldown.get_drilldown(
        session, context, category=category, filter_name=filter, window_days=window_days
    )


@router.get("/metric-definitions", response_model=MetricDefinitionListResponse)
async def get_metric_definitions(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
) -> MetricDefinitionListResponse:
    return MetricDefinitionListResponse(
        items=await metric_definitions.get_metric_definitions(context)
    )


@router.get("/exports/{report_name}.csv")
async def export_report(
    report_name: ReportExportName,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    csv_content = await exports.export_report_csv(session, context, report_name=report_name)
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="grc-nexus-{report_name.value}-synthetic-demo.csv"'
            ),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Data-Classification": "synthetic-demo",
        },
    )


@router.get("/schedules", response_model=ReportScheduleListResponse)
async def list_report_schedules(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ReportScheduleListResponse:
    items = await schedules.list_report_schedules(session, context)
    return ReportScheduleListResponse(
        items=[ReportScheduleRead.model_validate(item) for item in items]
    )


@router.post("/schedules", response_model=ReportScheduleRead, status_code=201)
async def create_report_schedule(
    payload: ReportScheduleCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ReportScheduleRead:
    schedule = await schedules.create_report_schedule(session, context, payload)
    return ReportScheduleRead.model_validate(schedule)


@router.patch("/schedules/{schedule_id}", response_model=ReportScheduleRead)
async def update_report_schedule(
    schedule_id: uuid.UUID,
    payload: ReportScheduleUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ReportScheduleRead:
    schedule = await schedules.update_report_schedule(session, context, schedule_id, payload)
    return ReportScheduleRead.model_validate(schedule)


@router.delete("/schedules/{schedule_id}", status_code=204)
async def delete_report_schedule(
    schedule_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    await schedules.delete_report_schedule(session, context, schedule_id)
    return Response(status_code=204)
