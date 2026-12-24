"""Audit event API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.audit import service
from app.modules.audit.schemas import AuditEventListResponse

router = APIRouter(prefix="/organizations/{organization_id}", tags=["audit"])


@router.get("/audit-events", response_model=AuditEventListResponse)
async def list_audit_events(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditEventListResponse:
    items = await service.list_audit_events(session, context, limit=limit, offset=offset)
    return AuditEventListResponse(items=items, limit=limit, offset=offset)
