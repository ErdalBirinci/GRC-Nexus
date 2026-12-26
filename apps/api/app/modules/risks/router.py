"""Phase 3 risk management API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.risks import service
from app.modules.risks.schemas import (
    RiskAcceptanceCreate,
    RiskAcceptanceDecisionRequest,
    RiskAcceptanceRead,
    RiskCategoryListResponse,
    RiskControlLinkRead,
    RiskControlLinkUpsert,
    RiskCreate,
    RiskDetailRead,
    RiskListResponse,
    RiskTreatmentCreate,
    RiskTreatmentRead,
    RiskTreatmentUpdate,
    RiskUpdate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["risks"])


@router.get("/risk-categories", response_model=RiskCategoryListResponse)
async def list_risk_categories(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskCategoryListResponse:
    return RiskCategoryListResponse(items=await service.list_risk_categories(session, context))


@router.get("/risks", response_model=RiskListResponse)
async def list_risks(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskListResponse:
    return RiskListResponse(items=await service.list_risks(session, context))


@router.post("/risks", response_model=RiskDetailRead, status_code=201)
async def create_risk(
    payload: RiskCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskDetailRead:
    return await service.create_risk(session, context, payload)


@router.get("/risks/{risk_id}", response_model=RiskDetailRead)
async def get_risk(
    risk_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskDetailRead:
    return await service.get_risk(session, context, risk_id)


@router.patch("/risks/{risk_id}", response_model=RiskDetailRead)
async def update_risk(
    risk_id: uuid.UUID,
    payload: RiskUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskDetailRead:
    return await service.update_risk(session, context, risk_id, payload)


@router.put("/risks/{risk_id}/controls/{control_id}", response_model=RiskControlLinkRead)
async def upsert_risk_control(
    risk_id: uuid.UUID,
    control_id: uuid.UUID,
    payload: RiskControlLinkUpsert,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskControlLinkRead:
    return await service.upsert_risk_control(session, context, risk_id, control_id, payload)


@router.delete("/risks/{risk_id}/controls/{control_id}", status_code=204)
async def remove_risk_control(
    risk_id: uuid.UUID,
    control_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    await service.remove_risk_control(session, context, risk_id, control_id)
    return Response(status_code=204)


@router.post(
    "/risks/{risk_id}/treatments",
    response_model=RiskTreatmentRead,
    status_code=201,
)
async def create_risk_treatment(
    risk_id: uuid.UUID,
    payload: RiskTreatmentCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskTreatmentRead:
    return await service.create_risk_treatment(session, context, risk_id, payload)


@router.patch(
    "/risks/{risk_id}/treatments/{treatment_id}",
    response_model=RiskTreatmentRead,
)
async def update_risk_treatment(
    risk_id: uuid.UUID,
    treatment_id: uuid.UUID,
    payload: RiskTreatmentUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskTreatmentRead:
    return await service.update_risk_treatment(session, context, risk_id, treatment_id, payload)


@router.get("/risks/{risk_id}/acceptances", response_model=list[RiskAcceptanceRead])
async def list_risk_acceptances(
    risk_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[RiskAcceptanceRead]:
    return await service.list_risk_acceptances(session, context, risk_id)


@router.post("/risks/{risk_id}/acceptances", response_model=RiskAcceptanceRead, status_code=201)
async def create_risk_acceptance(
    risk_id: uuid.UUID,
    payload: RiskAcceptanceCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskAcceptanceRead:
    return await service.create_risk_acceptance(session, context, risk_id, payload)


@router.post(
    "/risks/{risk_id}/acceptances/{acceptance_id}/decision",
    response_model=RiskAcceptanceRead,
)
async def decide_risk_acceptance(
    risk_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    payload: RiskAcceptanceDecisionRequest,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RiskAcceptanceRead:
    return await service.decide_risk_acceptance(session, context, risk_id, acceptance_id, payload)
