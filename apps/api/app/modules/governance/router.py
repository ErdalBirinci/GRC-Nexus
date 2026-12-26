"""Governance API routes for AI systems and regulatory updates."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.governance import service
from app.modules.governance.dependencies import get_governance_tenant_context
from app.modules.governance.schemas import (
    AiLifecycleStatus,
    AiRiskClassification,
    AiSystemCreate,
    AiSystemListResponse,
    AiSystemRead,
    AiSystemUpdate,
    RegulatoryImpactLevel,
    RegulatoryUpdateCreate,
    RegulatoryUpdateListResponse,
    RegulatoryUpdateRead,
    RegulatoryUpdateStatus,
    RegulatoryUpdateUpdate,
)

router = APIRouter(prefix="/governance", tags=["governance"])


@router.get("/ai-systems", response_model=AiSystemListResponse)
async def list_ai_systems(
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    lifecycle_status: Annotated[AiLifecycleStatus | None, Query()] = None,
    risk_classification: Annotated[AiRiskClassification | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AiSystemListResponse:
    items, total = await service.list_ai_systems(
        session,
        context,
        search=search,
        lifecycle_status=lifecycle_status,
        risk_classification=risk_classification,
        limit=limit,
        offset=offset,
    )
    return AiSystemListResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("/ai-systems", response_model=AiSystemRead, status_code=201)
async def create_ai_system(
    payload: AiSystemCreate,
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AiSystemRead:
    return await service.create_ai_system(session, context, payload)


@router.get("/ai-systems/{system_id}", response_model=AiSystemRead)
async def get_ai_system(
    system_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AiSystemRead:
    return await service.get_ai_system(session, context, system_id)


@router.patch("/ai-systems/{system_id}", response_model=AiSystemRead)
async def update_ai_system(
    system_id: uuid.UUID,
    payload: AiSystemUpdate,
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AiSystemRead:
    return await service.update_ai_system(session, context, system_id, payload)


@router.get("/regulatory-updates", response_model=RegulatoryUpdateListResponse)
async def list_regulatory_updates(
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: Annotated[RegulatoryUpdateStatus | None, Query()] = None,
    impact_level: Annotated[RegulatoryImpactLevel | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RegulatoryUpdateListResponse:
    items, total = await service.list_regulatory_updates(
        session,
        context,
        search=search,
        status=status,
        impact_level=impact_level,
        limit=limit,
        offset=offset,
    )
    return RegulatoryUpdateListResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("/regulatory-updates", response_model=RegulatoryUpdateRead, status_code=201)
async def create_regulatory_update(
    payload: RegulatoryUpdateCreate,
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RegulatoryUpdateRead:
    return await service.create_regulatory_update(session, context, payload)


@router.get("/regulatory-updates/{update_id}", response_model=RegulatoryUpdateRead)
async def get_regulatory_update(
    update_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RegulatoryUpdateRead:
    return await service.get_regulatory_update(session, context, update_id)


@router.patch("/regulatory-updates/{update_id}", response_model=RegulatoryUpdateRead)
async def update_regulatory_update(
    update_id: uuid.UUID,
    payload: RegulatoryUpdateUpdate,
    context: Annotated[TenantContext, Depends(get_governance_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RegulatoryUpdateRead:
    return await service.update_regulatory_update(session, context, update_id, payload)
