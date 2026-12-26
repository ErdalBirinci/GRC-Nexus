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
    ControlStatus,
    ControlUpdate,
    CrossFrameworkMappingCreate,
    CrossFrameworkMappingListResponse,
    CrossFrameworkMappingRead,
    CrossFrameworkMappingReview,
    FrameworkListResponse,
    FrameworkVersionCreate,
    FrameworkVersionListResponse,
    FrameworkVersionRead,
    FrameworkVersionStatus,
    FrameworkVersionUpdate,
    MappingApprovalStatus,
    MappingRead,
    MappingUpsert,
    RequirementListResponse,
    SoAApplicability,
    SoAApprovalStatus,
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
    q: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> RequirementListResponse:
    items, total = await service.list_requirements(
        session,
        context,
        framework_id=framework_id,
        q=q,
        page=page,
        page_size=page_size,
    )
    return RequirementListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/controls", response_model=ControlListResponse)
async def list_controls(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    q: Annotated[str | None, Query(max_length=120)] = None,
    implementation_status: Annotated[ControlStatus | None, Query()] = None,
    owner_membership_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ControlListResponse:
    items, total = await service.list_controls(
        session,
        context,
        q=q,
        implementation_status=implementation_status,
        owner_membership_id=owner_membership_id,
        page=page,
        page_size=page_size,
    )
    return ControlListResponse(items=items, total=total, page=page, page_size=page_size)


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
    q: Annotated[str | None, Query(max_length=120)] = None,
    applicability: Annotated[SoAApplicability | None, Query()] = None,
    approval_status: Annotated[SoAApprovalStatus | None, Query()] = None,
    framework_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> SoAListResponse:
    items, total = await service.list_soa(
        session,
        context,
        q=q,
        applicability=applicability,
        approval_status=approval_status,
        framework_id=framework_id,
        page=page,
        page_size=page_size,
    )
    return SoAListResponse(items=items, total=total, page=page, page_size=page_size)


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


@router.get("/framework-versions", response_model=FrameworkVersionListResponse)
async def list_framework_versions(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    framework_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[FrameworkVersionStatus | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> FrameworkVersionListResponse:
    items, total = await service.list_framework_versions(
        session,
        context,
        framework_id=framework_id,
        status=status,
        page=page,
        page_size=page_size,
    )
    return FrameworkVersionListResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/framework-versions", response_model=FrameworkVersionRead, status_code=201)
async def create_framework_version(
    payload: FrameworkVersionCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FrameworkVersionRead:
    return await service.create_framework_version(session, context, payload)


@router.patch("/framework-versions/{version_id}", response_model=FrameworkVersionRead)
async def update_framework_version(
    version_id: uuid.UUID,
    payload: FrameworkVersionUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FrameworkVersionRead:
    return await service.update_framework_version(session, context, version_id, payload)


@router.get("/cross-framework-mappings", response_model=CrossFrameworkMappingListResponse)
async def list_cross_framework_mappings(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: Annotated[MappingApprovalStatus | None, Query()] = None,
    source_requirement_id: Annotated[uuid.UUID | None, Query()] = None,
    target_requirement_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CrossFrameworkMappingListResponse:
    items, total = await service.list_cross_framework_mappings(
        session,
        context,
        status=status,
        source_requirement_id=source_requirement_id,
        target_requirement_id=target_requirement_id,
        page=page,
        page_size=page_size,
    )
    return CrossFrameworkMappingListResponse(
        items=items, total=total, page=page, page_size=page_size
    )


@router.post("/cross-framework-mappings", response_model=CrossFrameworkMappingRead, status_code=201)
async def create_cross_framework_mapping(
    payload: CrossFrameworkMappingCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CrossFrameworkMappingRead:
    return await service.create_cross_framework_mapping(session, context, payload)


@router.patch(
    "/cross-framework-mappings/{mapping_id}/review",
    response_model=CrossFrameworkMappingRead,
)
async def review_cross_framework_mapping(
    mapping_id: uuid.UUID,
    payload: CrossFrameworkMappingReview,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CrossFrameworkMappingRead:
    return await service.review_cross_framework_mapping(session, context, mapping_id, payload)
