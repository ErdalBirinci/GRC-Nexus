"""Organization API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import CurrentUser, TenantContext, get_current_user, get_tenant_context
from app.modules.organizations import service
from app.modules.organizations.schemas import (
    OrganizationListItem,
    OrganizationListResponse,
    OrganizationRead,
    OrganizationUpdate,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("", response_model=OrganizationListResponse)
async def list_organizations(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrganizationListResponse:
    items: list[OrganizationListItem] = await service.list_user_organizations(session, current_user)
    return OrganizationListResponse(items=items)


@router.get("/{organization_id}", response_model=OrganizationRead)
async def get_organization(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrganizationRead:
    return await service.get_current_organization(session, context)


@router.patch("/{organization_id}", response_model=OrganizationRead)
async def update_organization(
    payload: OrganizationUpdate,
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrganizationRead:
    return await service.update_current_organization(session, context, payload)
