"""Global search API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.search import service
from app.modules.search.dependencies import get_search_tenant_context
from app.modules.search.schemas import SearchResponse

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse)
async def search(
    context: Annotated[TenantContext, Depends(get_search_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    q: Annotated[str, Query(min_length=2, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> SearchResponse:
    return await service.search(session, context, q, limit)
