"""Remediation SLA API routes."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.remediation import service
from app.modules.remediation.dependencies import get_remediation_tenant_context
from app.modules.remediation.schemas import (
    EscalationListResponse,
    EscalationRead,
    EscalationSourceType,
    EscalationStatus,
    EscalationUpdate,
)

router = APIRouter(prefix="/remediation", tags=["remediation"])


@router.get("/escalations", response_model=EscalationListResponse)
async def list_escalations(
    context: Annotated[TenantContext, Depends(get_remediation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: EscalationStatus | None = None,
    source_type: EscalationSourceType | None = None,
) -> EscalationListResponse:
    return await service.list_escalations(session, context, status=status, source_type=source_type)


@router.post("/escalations/scan", response_model=EscalationListResponse)
async def scan_escalations(
    context: Annotated[TenantContext, Depends(get_remediation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    as_of: date | None = None,
) -> EscalationListResponse:
    return await service.scan_and_escalate(session, context, as_of=as_of)


@router.patch("/escalations/{escalation_id}", response_model=EscalationRead)
async def update_escalation(
    escalation_id: uuid.UUID,
    payload: EscalationUpdate,
    context: Annotated[TenantContext, Depends(get_remediation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EscalationRead:
    return await service.update_escalation(session, context, escalation_id, payload)
