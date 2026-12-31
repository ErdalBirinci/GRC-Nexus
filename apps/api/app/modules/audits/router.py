"""Phase 5 audit, finding and corrective action API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.audits import package, service
from app.modules.audits.schemas import (
    ActionClosureApprovalCreate,
    ActionCommentCreate,
    ActionCommentRead,
    ActionCreate,
    ActionEvidenceLinkCreate,
    ActionEvidenceLinkRead,
    ActionListResponse,
    ActionRead,
    ActionUpdate,
    AuditApprovalCreate,
    AuditControlRead,
    AuditControlUpsert,
    AuditCreate,
    AuditDetailRead,
    AuditListResponse,
    AuditTestCreate,
    AuditTestRead,
    AuditTestUpdate,
    AuditUpdate,
    EvidenceOptionListResponse,
    FindingCreate,
    FindingRead,
    FindingUpdate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["audits"])


@router.get("/audits", response_model=AuditListResponse)
async def list_audits(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditListResponse:
    return AuditListResponse(items=await service.list_audits(session, context))


@router.post("/audits", response_model=AuditDetailRead, status_code=201)
async def create_audit(
    payload: AuditCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditDetailRead:
    return await service.create_audit(session, context, payload)


@router.get("/audits/{audit_id}", response_model=AuditDetailRead)
async def get_audit(
    audit_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditDetailRead:
    return await service.get_audit(session, context, audit_id)


@router.get("/audits/{audit_id}/package.zip")
async def export_audit_package(
    audit_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    filename, content = await package.export_audit_package(session, context, audit_id)
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Data-Classification": "synthetic-demo",
        },
    )


@router.patch("/audits/{audit_id}", response_model=AuditDetailRead)
async def update_audit(
    audit_id: uuid.UUID,
    payload: AuditUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditDetailRead:
    return await service.update_audit(session, context, audit_id, payload)


@router.post("/audits/{audit_id}/approval", response_model=AuditDetailRead)
async def decide_audit_approval(
    audit_id: uuid.UUID,
    payload: AuditApprovalCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditDetailRead:
    return await service.decide_audit_approval(session, context, audit_id, payload)


@router.put("/audits/{audit_id}/controls/{control_id}", response_model=AuditControlRead)
async def add_audit_control(
    audit_id: uuid.UUID,
    control_id: uuid.UUID,
    payload: AuditControlUpsert,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditControlRead:
    return await service.add_audit_control(session, context, audit_id, control_id, payload)


@router.delete("/audits/{audit_id}/controls/{control_id}", status_code=204)
async def remove_audit_control(
    audit_id: uuid.UUID,
    control_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    await service.remove_audit_control(session, context, audit_id, control_id)
    return Response(status_code=204)


@router.post("/audits/{audit_id}/tests", response_model=AuditTestRead, status_code=201)
async def create_audit_test(
    audit_id: uuid.UUID,
    payload: AuditTestCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditTestRead:
    return await service.create_audit_test(session, context, audit_id, payload)


@router.patch("/audits/{audit_id}/tests/{test_id}", response_model=AuditTestRead)
async def update_audit_test(
    audit_id: uuid.UUID,
    test_id: uuid.UUID,
    payload: AuditTestUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuditTestRead:
    return await service.update_audit_test(session, context, audit_id, test_id, payload)


@router.post("/audits/{audit_id}/findings", response_model=FindingRead, status_code=201)
async def create_finding(
    audit_id: uuid.UUID,
    payload: FindingCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FindingRead:
    return await service.create_finding(session, context, audit_id, payload)


@router.patch("/findings/{finding_id}", response_model=FindingRead)
async def update_finding(
    finding_id: uuid.UUID,
    payload: FindingUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> FindingRead:
    return await service.update_finding(session, context, finding_id, payload)


@router.post("/findings/{finding_id}/actions", response_model=ActionRead, status_code=201)
async def create_finding_action(
    finding_id: uuid.UUID,
    payload: ActionCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ActionRead:
    return await service.create_finding_action(session, context, finding_id, payload)


@router.get("/action-evidence-options", response_model=EvidenceOptionListResponse)
async def list_action_evidence_options(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvidenceOptionListResponse:
    return EvidenceOptionListResponse(
        items=await service.list_action_evidence_options(session, context)
    )


@router.get("/actions", response_model=ActionListResponse)
async def list_actions(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ActionListResponse:
    return ActionListResponse(items=await service.list_actions(session, context))


@router.post("/actions", response_model=ActionRead, status_code=201)
async def create_action(
    payload: ActionCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ActionRead:
    return await service.create_action(session, context, payload)


@router.patch("/actions/{action_id}", response_model=ActionRead)
async def update_action(
    action_id: uuid.UUID,
    payload: ActionUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ActionRead:
    return await service.update_action(session, context, action_id, payload)


@router.post("/actions/{action_id}/closure-approval", response_model=ActionRead)
async def decide_action_closure(
    action_id: uuid.UUID,
    payload: ActionClosureApprovalCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ActionRead:
    return await service.decide_action_closure(session, context, action_id, payload)


@router.post("/actions/{action_id}/comments", response_model=ActionCommentRead, status_code=201)
async def add_action_comment(
    action_id: uuid.UUID,
    payload: ActionCommentCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ActionCommentRead:
    return await service.add_action_comment(session, context, action_id, payload)


@router.post(
    "/actions/{action_id}/evidence",
    response_model=ActionEvidenceLinkRead,
    status_code=201,
)
async def link_action_evidence(
    action_id: uuid.UUID,
    payload: ActionEvidenceLinkCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ActionEvidenceLinkRead:
    return await service.link_action_evidence(session, context, action_id, payload)


@router.delete("/actions/{action_id}/evidence/{evidence_id}", status_code=204)
async def unlink_action_evidence(
    action_id: uuid.UUID,
    evidence_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    await service.unlink_action_evidence(session, context, action_id, evidence_id)
    return Response(status_code=204)
