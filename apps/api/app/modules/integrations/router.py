"""Integration Hub API routes."""

import uuid
from typing import Annotated, cast
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_session
from app.core.errors import request_id_from
from app.core.rate_limit import enforce_rate_limit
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
    OAuthAuthorizeRead,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


@router.get("/catalog", response_model=ConnectorListResponse)
async def list_connector_catalog(
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
) -> ConnectorListResponse:
    return await service.list_catalog(context)


@router.get("/oauth/callback")
async def integration_oauth_callback(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    code: Annotated[str | None, Query(max_length=4096)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> RedirectResponse:
    settings = _settings(request)
    await enforce_rate_limit(
        request=request, settings=settings, scope="integrations.oauth_callback"
    )
    result = await service.complete_oauth_authorization(
        session,
        settings=settings,
        request_id=request_id_from(request),
        state=state or "",
        code=code or "",
        provider_error=error,
        transaction_state=request.cookies.get(service.OAUTH_TRANSACTION_COOKIE, ""),
    )
    params = {"oauth": "success" if result.success else "error"}
    if result.integration_id is not None:
        params["integration_id"] = str(result.integration_id)
    if result.reason:
        params["reason"] = result.reason
    redirect_url = f"{settings.integration_oauth_post_redirect_url}?{urlencode(params)}"
    response = RedirectResponse(url=redirect_url, status_code=303)
    response.delete_cookie(
        service.OAUTH_TRANSACTION_COOKIE,
        path=service.oauth_cookie_path(settings),
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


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


@router.post("/{integration_id}/oauth/authorize", response_model=OAuthAuthorizeRead)
async def start_integration_oauth(
    integration_id: uuid.UUID,
    request: Request,
    response: Response,
    context: Annotated[TenantContext, Depends(get_integration_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OAuthAuthorizeRead:
    settings = _settings(request)
    started = await service.start_oauth_authorization(
        session, context, integration_id, settings=settings
    )
    response.set_cookie(
        key=service.OAUTH_TRANSACTION_COOKIE,
        value=started.state_token,
        max_age=started.max_age_seconds,
        path=started.cookie_path,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return OAuthAuthorizeRead(
        authorization_url=started.authorization_url, expires_at=started.expires_at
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
