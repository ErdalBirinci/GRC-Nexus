"""Tenant resolution for vendor API routes without an organization path segment."""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import CurrentUser, TenantContext, get_current_user, get_tenant_context


async def get_vendor_tenant_context(
    request: Request,
    organization_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TenantContext:
    """Resolve tenant context from the required organization_id query parameter."""

    return await get_tenant_context(request, organization_id, current_user, session)
