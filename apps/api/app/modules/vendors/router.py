"""Vendor risk register API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.vendors import service
from app.modules.vendors.dependencies import get_vendor_tenant_context
from app.modules.vendors.schemas import (
    VendorAssessmentCreate,
    VendorAssessmentListResponse,
    VendorAssessmentRead,
    VendorCreate,
    VendorCriticality,
    VendorDetailRead,
    VendorListResponse,
    VendorQuestionnaireCreate,
    VendorQuestionnaireDetailRead,
    VendorQuestionnaireListResponse,
    VendorQuestionnaireSubmit,
    VendorStatus,
    VendorUpdate,
)

router = APIRouter(prefix="/vendors", tags=["vendors"])


@router.get("", response_model=VendorListResponse)
async def list_vendors(
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: VendorStatus | None = None,
    criticality: VendorCriticality | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VendorListResponse:
    return await service.list_vendors(
        session,
        context,
        search=search,
        status=status,
        criticality=criticality,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=VendorDetailRead, status_code=201)
async def create_vendor(
    payload: VendorCreate,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorDetailRead:
    return await service.create_vendor(session, context, payload)


@router.get("/{vendor_id}", response_model=VendorDetailRead)
async def get_vendor(
    vendor_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorDetailRead:
    return await service.get_vendor(session, context, vendor_id)


@router.patch("/{vendor_id}", response_model=VendorDetailRead)
async def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorUpdate,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorDetailRead:
    return await service.update_vendor(session, context, vendor_id, payload)


@router.get("/{vendor_id}/assessments", response_model=VendorAssessmentListResponse)
async def list_vendor_assessments(
    vendor_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorAssessmentListResponse:
    return VendorAssessmentListResponse(
        items=await service.list_vendor_assessments(session, context, vendor_id)
    )


@router.post(
    "/{vendor_id}/assessments",
    response_model=VendorAssessmentRead,
    status_code=201,
)
async def create_vendor_assessment(
    vendor_id: uuid.UUID,
    payload: VendorAssessmentCreate,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorAssessmentRead:
    return await service.create_vendor_assessment(session, context, vendor_id, payload)


@router.get("/{vendor_id}/questionnaires", response_model=VendorQuestionnaireListResponse)
async def list_vendor_questionnaires(
    vendor_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorQuestionnaireListResponse:
    return VendorQuestionnaireListResponse(
        items=await service.list_vendor_questionnaires(session, context, vendor_id)
    )


@router.post(
    "/{vendor_id}/questionnaires",
    response_model=VendorQuestionnaireDetailRead,
    status_code=201,
)
async def create_vendor_questionnaire(
    vendor_id: uuid.UUID,
    payload: VendorQuestionnaireCreate,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorQuestionnaireDetailRead:
    return await service.create_vendor_questionnaire(session, context, vendor_id, payload)


@router.get(
    "/{vendor_id}/questionnaires/{questionnaire_id}",
    response_model=VendorQuestionnaireDetailRead,
)
async def get_vendor_questionnaire(
    vendor_id: uuid.UUID,
    questionnaire_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorQuestionnaireDetailRead:
    return await service.get_vendor_questionnaire(session, context, vendor_id, questionnaire_id)


@router.post(
    "/{vendor_id}/questionnaires/{questionnaire_id}/send",
    response_model=VendorQuestionnaireDetailRead,
)
async def send_vendor_questionnaire(
    vendor_id: uuid.UUID,
    questionnaire_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorQuestionnaireDetailRead:
    return await service.send_vendor_questionnaire(session, context, vendor_id, questionnaire_id)


@router.post(
    "/{vendor_id}/questionnaires/{questionnaire_id}/submit",
    response_model=VendorQuestionnaireDetailRead,
)
async def submit_vendor_questionnaire(
    vendor_id: uuid.UUID,
    questionnaire_id: uuid.UUID,
    payload: VendorQuestionnaireSubmit,
    context: Annotated[TenantContext, Depends(get_vendor_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VendorQuestionnaireDetailRead:
    return await service.submit_vendor_questionnaire(
        session, context, vendor_id, questionnaire_id, payload
    )
