"""FastAPI dependencies for AI drafting routes."""

import uuid
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import CurrentUser, TenantContext, get_current_user, get_tenant_context
from app.modules.ai.providers import AIProvider, resolve_default_provider
from app.modules.ai.settings import AISettings


async def get_ai_tenant_context(
    request: Request,
    organization_id: uuid.UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TenantContext:
    """Resolve tenant context from the required organization_id query parameter."""

    return await get_tenant_context(request, organization_id, current_user, session)


def get_ai_settings() -> AISettings:
    return AISettings()


def get_ai_provider(
    request: Request,
    settings: Annotated[AISettings, Depends(get_ai_settings)],
) -> AIProvider:
    override = getattr(request.app.state, "ai_provider", None)
    if override is not None:
        return cast(AIProvider, override)
    return resolve_default_provider(settings)
