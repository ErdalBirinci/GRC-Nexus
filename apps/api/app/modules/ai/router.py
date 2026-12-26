"""AI drafting API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.ai import service
from app.modules.ai.dependencies import (
    get_ai_provider,
    get_ai_settings,
    get_ai_tenant_context,
)
from app.modules.ai.providers import AIProvider
from app.modules.ai.schemas import AIDraftCreate, AIDraftRead
from app.modules.ai.settings import AISettings

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/drafts", response_model=AIDraftRead, status_code=201)
async def create_ai_draft(
    payload: AIDraftCreate,
    context: Annotated[TenantContext, Depends(get_ai_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[AISettings, Depends(get_ai_settings)],
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
) -> AIDraftRead:
    return await service.create_draft(
        session,
        context,
        payload,
        settings=settings,
        provider=provider,
    )
