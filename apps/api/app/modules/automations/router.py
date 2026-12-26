"""Automation Engine API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.automations import service
from app.modules.automations.catalog import WorkflowTriggerType
from app.modules.automations.dependencies import get_automation_tenant_context
from app.modules.automations.schemas import (
    AutomationRunRead,
    RunListResponse,
    RunStatus,
    TemplateListResponse,
    WorkflowCreate,
    WorkflowListResponse,
    WorkflowRead,
    WorkflowStatus,
    WorkflowUpdate,
)

router = APIRouter(prefix="/automations", tags=["automations"])


@router.get("/templates", response_model=TemplateListResponse)
async def list_templates(
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
) -> TemplateListResponse:
    context.require(PermissionCode.AUTOMATION_READ)
    return service.list_templates()


@router.get("/workflows", response_model=WorkflowListResponse)
async def list_workflows(
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: WorkflowStatus | None = None,
    trigger_type: WorkflowTriggerType | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WorkflowListResponse:
    return await service.list_workflows(
        session,
        context,
        search=search,
        status=status,
        trigger_type=trigger_type,
        limit=limit,
        offset=offset,
    )


@router.post("/workflows", response_model=WorkflowRead, status_code=201)
async def create_workflow(
    payload: WorkflowCreate,
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> WorkflowRead:
    return await service.create_workflow(session, context, payload)


@router.get("/workflows/{workflow_id}", response_model=WorkflowRead)
async def get_workflow(
    workflow_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> WorkflowRead:
    return await service.get_workflow(session, context, workflow_id)


@router.patch("/workflows/{workflow_id}", response_model=WorkflowRead)
async def update_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowUpdate,
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> WorkflowRead:
    return await service.update_workflow(session, context, workflow_id, payload)


@router.post("/workflows/{workflow_id}/runs", response_model=AutomationRunRead, status_code=201)
async def run_workflow_manually(
    workflow_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AutomationRunRead:
    return await service.run_workflow_manually(session, context, workflow_id)


@router.get("/runs", response_model=RunListResponse)
async def list_runs(
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    workflow_id: uuid.UUID | None = None,
    status: RunStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RunListResponse:
    return await service.list_runs(
        session,
        context,
        workflow_id=workflow_id,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get("/runs/{run_id}", response_model=AutomationRunRead)
async def get_run(
    run_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AutomationRunRead:
    return await service.get_run(session, context, run_id)


@router.post("/runs/{run_id}/retry", response_model=AutomationRunRead, status_code=201)
async def retry_run(
    run_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_automation_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AutomationRunRead:
    return await service.retry_run(session, context, run_id)
