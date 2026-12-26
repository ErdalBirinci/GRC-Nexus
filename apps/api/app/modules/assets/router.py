"""Asset register API routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.assets import service
from app.modules.assets.schemas import (
    AssetCreate,
    AssetCriticality,
    AssetListResponse,
    AssetRead,
    AssetStatus,
    AssetType,
    AssetUpdate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["assets"])


@router.get("/assets", response_model=AssetListResponse)
async def list_assets(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    q: Annotated[str | None, Query(max_length=120)] = None,
    asset_type: Annotated[AssetType | None, Query()] = None,
    criticality: Annotated[AssetCriticality | None, Query()] = None,
    status: Annotated[AssetStatus | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AssetListResponse:
    items, total = await service.list_assets(
        session,
        context,
        q=q,
        asset_type=asset_type,
        criticality=criticality,
        status=status,
        page=page,
        page_size=page_size,
    )
    return AssetListResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/assets", response_model=AssetRead, status_code=201)
async def create_asset(
    payload: AssetCreate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AssetRead:
    return await service.create_asset(session, context, payload)


@router.get("/assets/{asset_id}", response_model=AssetRead)
async def get_asset(
    asset_id: uuid.UUID,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AssetRead:
    return await service.get_asset(session, context, asset_id)


@router.patch("/assets/{asset_id}", response_model=AssetRead)
async def update_asset(
    asset_id: uuid.UUID,
    payload: AssetUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AssetRead:
    return await service.update_asset(session, context, asset_id, payload)
