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
    BreachStatus,
    ConsentLawfulBasis,
    ConsentStatus,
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
    PrivacyBreachCreate,
    PrivacyBreachListResponse,
    PrivacyBreachRead,
    PrivacyBreachUpdate,
    PrivacyConsentCreate,
    PrivacyConsentListResponse,
    PrivacyConsentRead,
    PrivacyConsentUpdate,
    PrivacyRiskRating,
    PrivacyTransferCreate,
    PrivacyTransferListResponse,
    PrivacyTransferRead,
    PrivacyTransferUpdate,
    ProcessingActivityCreate,
    ProcessingActivityListResponse,
    ProcessingActivityRead,
    ProcessingActivityStatus,
    ProcessingActivityUpdate,
    TransferMechanism,
    TransferStatus,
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


@router.get("/breaches", response_model=PrivacyBreachListResponse)
async def list_breaches(
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: BreachStatus | None = None,
    risk_level: PrivacyRiskRating | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PrivacyBreachListResponse:
    return await service.list_breaches(
        session,
        context,
        status=status,
        risk_level=risk_level,
        limit=limit,
        offset=offset,
    )


@router.post("/breaches", response_model=PrivacyBreachRead, status_code=201)
async def create_breach(
    payload: PrivacyBreachCreate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyBreachRead:
    return await service.create_breach(session, context, payload)


@router.get("/breaches/{breach_id}", response_model=PrivacyBreachRead)
async def get_breach(
    breach_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyBreachRead:
    return await service.get_breach(session, context, breach_id)


@router.patch("/breaches/{breach_id}", response_model=PrivacyBreachRead)
async def update_breach(
    breach_id: uuid.UUID,
    payload: PrivacyBreachUpdate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyBreachRead:
    return await service.update_breach(session, context, breach_id, payload)


@router.get("/transfers", response_model=PrivacyTransferListResponse)
async def list_transfers(
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: TransferStatus | None = None,
    mechanism: TransferMechanism | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PrivacyTransferListResponse:
    return await service.list_transfers(
        session,
        context,
        status=status,
        mechanism=mechanism,
        limit=limit,
        offset=offset,
    )


@router.post("/transfers", response_model=PrivacyTransferRead, status_code=201)
async def create_transfer(
    payload: PrivacyTransferCreate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyTransferRead:
    return await service.create_transfer(session, context, payload)


@router.get("/transfers/{transfer_id}", response_model=PrivacyTransferRead)
async def get_transfer(
    transfer_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyTransferRead:
    return await service.get_transfer(session, context, transfer_id)


@router.patch("/transfers/{transfer_id}", response_model=PrivacyTransferRead)
async def update_transfer(
    transfer_id: uuid.UUID,
    payload: PrivacyTransferUpdate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyTransferRead:
    return await service.update_transfer(session, context, transfer_id, payload)


@router.get("/consents", response_model=PrivacyConsentListResponse)
async def list_consents(
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: ConsentStatus | None = None,
    lawful_basis: ConsentLawfulBasis | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PrivacyConsentListResponse:
    return await service.list_consents(
        session,
        context,
        status=status,
        lawful_basis=lawful_basis,
        limit=limit,
        offset=offset,
    )


@router.post("/consents", response_model=PrivacyConsentRead, status_code=201)
async def create_consent(
    payload: PrivacyConsentCreate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyConsentRead:
    return await service.create_consent(session, context, payload)


@router.get("/consents/{consent_id}", response_model=PrivacyConsentRead)
async def get_consent(
    consent_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyConsentRead:
    return await service.get_consent(session, context, consent_id)


@router.patch("/consents/{consent_id}", response_model=PrivacyConsentRead)
async def update_consent(
    consent_id: uuid.UUID,
    payload: PrivacyConsentUpdate,
    context: Annotated[TenantContext, Depends(get_privacy_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PrivacyConsentRead:
    return await service.update_consent(session, context, consent_id, payload)
