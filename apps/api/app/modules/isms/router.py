"""Phase 2 ISMS API routes for frameworks, controls, assessments and SoA."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.isms import service
from app.modules.isms.schemas import (
    AssessmentCreate,
    AssessmentRead,
    ControlCreate,
    ControlDetailRead,
    ControlListResponse,
    ControlUpdate,
    FrameworkListResponse,
    MappingRead,
    MappingUpsert,
    RequirementListResponse,
    SoAItemRead,
    SoAListResponse,
    SoAUpsert,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["isms"])


@router.get("/frameworks", response_model=FrameworkListResponse)
async def list_frameworks(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FrameworkListResponse:
    return FrameworkListResponse(items=await service.list_frameworks(session, context))


@router.get("/requirements", response_model=RequirementListResponse)
async def list_requirements(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    framework_id: Annotated[uuid.UUID | None, Query()] = None,
) -> RequirementListResponse:
    return RequirementListResponse(
        items=await service.list_requirements(session, context, framework_id=framework_id)
    )


@router.get("/controls", response_model=ControlListResponse)
async def list_controls(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ControlListResponse:
    return ControlListResponse(items=await service.list_controls(session, context))


@router.post("/controls", response_model=ControlDetailRead, status_code=201)
async def create_control(
    payload: ControlCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ControlDetailRead:
    return await service.create_control(session, context, payload)


@router.get("/controls/{control_id}", response_model=ControlDetailRead)
async def get_control(
    control_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ControlDetailRead:
    return await service.get_control(session, context, control_id)


@router.patch("/controls/{control_id}", response_model=ControlDetailRead)
async def update_control(
    control_id: uuid.UUID,
    payload: ControlUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ControlDetailRead:
    return await service.update_control(session, context, control_id, payload)


@router.put(
    "/controls/{control_id}/requirements/{requirement_id}",
    response_model=MappingRead,
)
async def upsert_mapping(
    control_id: uuid.UUID,
    requirement_id: uuid.UUID,
    payload: MappingUpsert,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MappingRead:
    return await service.upsert_mapping(session, context, control_id, requirement_id, payload)


@router.post(
    "/controls/{control_id}/assessments",
    response_model=AssessmentRead,
    status_code=201,
)
async def create_assessment(
    control_id: uuid.UUID,
    payload: AssessmentCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AssessmentRead:
    return await service.create_assessment(session, context, control_id, payload)


@router.get("/soa", response_model=SoAListResponse)
async def list_soa(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SoAListResponse:
    return SoAListResponse(items=await service.list_soa(session, context))


@router.get("/soa/export")
async def export_soa(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    csv_content = await service.export_soa_csv(session, context)
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="statement-of-applicability.csv"'},
    )


@router.put("/soa/{requirement_id}", response_model=SoAItemRead)
async def update_soa(
    requirement_id: uuid.UUID,
    payload: SoAUpsert,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SoAItemRead:
    return await service.update_soa(session, context, requirement_id, payload)
