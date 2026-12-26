"""Integration Hub API routes."""

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.integrations import service
from app.modules.integrations.catalog import ConnectorCategory
from app.modules.integrations.dependencies import get_integration_tenant_context
from app.modules.integrations.schemas import (
    ConnectorListResponse,
    IntegrationCreate,
    IntegrationListResponse,
    IntegrationRead,
    IntegrationStatus,
    IntegrationSyncListResponse,
    IntegrationSyncRead,
    IntegrationTestRead,
    IntegrationUpdate,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


@router.get("/catalog", response_model=ConnectorListResponse)
async def list_connector_catalog(
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
) -> ConnectorListResponse:
    return await service.list_catalog(context)


@router.get("", response_model=IntegrationListResponse)
async def list_integrations(
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: IntegrationStatus | None = None,
    category: ConnectorCategory | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IntegrationListResponse:
    return await service.list_integrations(
        session,
        context,
        search=search,
        status=status,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=IntegrationRead, status_code=201)
async def create_integration(
    payload: IntegrationCreate,
    request: Request,
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IntegrationRead:
    return await service.create_integration(session, context, payload, settings=_settings(request))


@router.get("/{integration_id}", response_model=IntegrationRead)
async def get_integration(
    integration_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IntegrationRead:
    return await service.get_integration(session, context, integration_id)


@router.patch("/{integration_id}", response_model=IntegrationRead)
async def update_integration(
    integration_id: uuid.UUID,
    payload: IntegrationUpdate,
    request: Request,
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IntegrationRead:
    return await service.update_integration(
        session, context, integration_id, payload, settings=_settings(request)
    )


@router.post("/{integration_id}/test", response_model=IntegrationTestRead)
async def test_integration(
    integration_id: uuid.UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IntegrationTestRead:
    return await service.test_integration(
        session, context, integration_id, settings=_settings(request)
    )


@router.post("/{integration_id}/syncs", response_model=IntegrationSyncRead, status_code=201)
async def run_integration_sync(
    integration_id: uuid.UUID,
    request: Request,
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> IntegrationSyncRead:
    return await service.run_sync(session, context, integration_id, settings=_settings(request))


@router.get("/{integration_id}/syncs", response_model=IntegrationSyncListResponse)
async def list_integration_syncs(
    integration_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IntegrationSyncListResponse:
    return await service.list_sync_runs(
        session, context, integration_id, limit=limit, offset=offset
    )
