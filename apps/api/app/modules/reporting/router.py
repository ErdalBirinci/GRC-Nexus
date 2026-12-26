"""Phase 6 executive dashboard and reporting API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.reporting import service
from app.modules.reporting.schemas import (
    DashboardRead,
    DrilldownRead,
    MetricDefinitionListResponse,
    ReportCategory,
    ReportExportName,
)

router = APIRouter(prefix="/organizations/{organization_id}/reports", tags=["reporting"])


@router.get("/dashboard", response_model=DashboardRead)
async def get_dashboard(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    window_days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> DashboardRead:
    return await service.get_dashboard(session, context, window_days=window_days)


@router.get("/drilldown", response_model=DrilldownRead)
async def get_drilldown(
    category: ReportCategory,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    filter: str = "all",
    window_days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> DrilldownRead:
    return await service.get_drilldown(
        session, context, category=category, filter_name=filter, window_days=window_days
    )


@router.get("/metric-definitions", response_model=MetricDefinitionListResponse)
async def get_metric_definitions(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
) -> MetricDefinitionListResponse:
    return MetricDefinitionListResponse(items=await service.get_metric_definitions(context))


@router.get("/exports/{report_name}.csv")
async def export_report(
    report_name: ReportExportName,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    csv_content = await service.export_report_csv(session, context, report_name=report_name)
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
