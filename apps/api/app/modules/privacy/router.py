"""Privacy operations API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.privacy import service
from app.modules.privacy.dependencies import get_privacy_tenant_context
from app.modules.privacy.schemas import (
    DpiaCreate,
    DpiaListResponse,
    DpiaRead,
    DpiaStatus,
    DpiaUpdate,
    DsrCreate,
    DsrListResponse,
    DsrRead,
    DsrStatus,
    DsrType,
    DsrUpdate,
    LawfulBasis,
    ProcessingActivityCreate,
    ProcessingActivityListResponse,
    ProcessingActivityRead,
    ProcessingActivityStatus,
    ProcessingActivityUpdate,
)

router = APIRouter(prefix="/privacy", tags=["privacy"])


@router.get("/processing-activities", response_model=ProcessingActivityListResponse)
async def list_processing_activities(
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: ProcessingActivityStatus | None = None,
    lawful_basis: LawfulBasis | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProcessingActivityListResponse:
    return await service.list_processing_activities(
        session,
        context,
        search=search,
        status=status,
        lawful_basis=lawful_basis,
        limit=limit,
        offset=offset,
    )


@router.post("/processing-activities", response_model=ProcessingActivityRead, status_code=201)
async def create_processing_activity(
    payload: ProcessingActivityCreate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProcessingActivityRead:
    return await service.create_processing_activity(session, context, payload)


@router.get("/processing-activities/{activity_id}", response_model=ProcessingActivityRead)
async def get_processing_activity(
    activity_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProcessingActivityRead:
    return await service.get_processing_activity(session, context, activity_id)


@router.patch("/processing-activities/{activity_id}", response_model=ProcessingActivityRead)
async def update_processing_activity(
    activity_id: uuid.UUID,
    payload: ProcessingActivityUpdate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProcessingActivityRead:
    return await service.update_processing_activity(session, context, activity_id, payload)


@router.get("/dpias", response_model=DpiaListResponse)
async def list_dpias(
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    activity_id: uuid.UUID | None = None,
    status: DpiaStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DpiaListResponse:
    return await service.list_dpias(
        session, context, activity_id=activity_id, status=status, limit=limit, offset=offset
    )


@router.post("/dpias", response_model=DpiaRead, status_code=201)
async def create_dpia(
    payload: DpiaCreate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DpiaRead:
    return await service.create_dpia(session, context, payload)


@router.get("/dpias/{dpia_id}", response_model=DpiaRead)
async def get_dpia(
    dpia_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DpiaRead:
    return await service.get_dpia(session, context, dpia_id)


@router.patch("/dpias/{dpia_id}", response_model=DpiaRead)
async def update_dpia(
    dpia_id: uuid.UUID,
    payload: DpiaUpdate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DpiaRead:
    return await service.update_dpia(session, context, dpia_id, payload)


@router.get("/data-subject-requests", response_model=DsrListResponse)
async def list_data_subject_requests(
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: DsrStatus | None = None,
    request_type: DsrType | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DsrListResponse:
    return await service.list_data_subject_requests(
        session,
        context,
        status=status,
        request_type=request_type,
        limit=limit,
        offset=offset,
    )


@router.post("/data-subject-requests", response_model=DsrRead, status_code=201)
async def create_data_subject_request(
    payload: DsrCreate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DsrRead:
    return await service.create_data_subject_request(session, context, payload)


@router.get("/data-subject-requests/{dsr_id}", response_model=DsrRead)
async def get_data_subject_request(
    dsr_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DsrRead:
    return await service.get_data_subject_request(session, context, dsr_id)


@router.patch("/data-subject-requests/{dsr_id}", response_model=DsrRead)
async def update_data_subject_request(
    dsr_id: uuid.UUID,
    payload: DsrUpdate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DsrRead:
    return await service.update_data_subject_request(session, context, dsr_id, payload)
