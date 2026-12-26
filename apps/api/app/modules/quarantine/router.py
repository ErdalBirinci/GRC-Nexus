"""Upload quarantine API routes."""

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.storage import EvidenceStorage
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.quarantine import service
from app.modules.quarantine.schemas import (
    QuarantineListResponse,
    QuarantineRead,
    QuarantineStatusFilter,
)

router = APIRouter(prefix="/organizations/{organization_id}/quarantine", tags=["quarantine"])


@router.get("", response_model=QuarantineListResponse)
async def list_quarantined_uploads(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: Annotated[QuarantineStatusFilter, Query()] = "quarantined",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QuarantineListResponse:
    return QuarantineListResponse(
        items=await service.list_quarantined_uploads(
            session, context, status=status, limit=limit, offset=offset
        )
    )


@router.post("/{quarantine_id}/purge", response_model=QuarantineRead)
async def purge_quarantined_upload(
    quarantine_id: uuid.UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> QuarantineRead:
    storage = cast(EvidenceStorage, request.app.state.evidence_storage)
    return await service.purge_quarantined_upload(session, context, quarantine_id, storage=storage)
