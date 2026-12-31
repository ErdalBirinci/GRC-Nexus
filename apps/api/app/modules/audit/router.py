"""Audit event API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.audit import service
from app.modules.audit.exports import build_audit_events_csv, build_audit_events_json
from app.modules.audit.schemas import AuditEventListResponse

router = APIRouter(prefix="/organizations/{organization_id}", tags=["audit"])

_EXPORT_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Data-Classification": "synthetic-demo",
}


@router.get("/audit-events", response_model=AuditEventListResponse)
async def list_audit_events(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditEventListResponse:
    items = await service.list_audit_events(session, context, limit=limit, offset=offset)
    return AuditEventListResponse(items=items, limit=limit, offset=offset)


@router.get("/audit-events/export.csv")
async def export_audit_events_csv(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    events = await service.export_audit_events(session, context)
    return Response(
        content=build_audit_events_csv(events),
        media_type="text/csv; charset=utf-8",
        headers={
            **_EXPORT_HEADERS,
            "Content-Disposition": (
                'attachment; filename="grc-nexus-audit-events-synthetic-demo.csv"'
            ),
        },
    )


@router.get("/audit-events/export.json")
async def export_audit_events_json(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    events = await service.export_audit_events(session, context)
    return Response(
        content=build_audit_events_json(events, organization_id=context.organization_id),
        media_type="application/json",
        headers={
            **_EXPORT_HEADERS,
            "Content-Disposition": (
                'attachment; filename="grc-nexus-audit-events-synthetic-demo.json"'
            ),
        },
    )
