"""Compliance coverage API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext, get_tenant_context
from app.modules.compliance import service
from app.modules.compliance.schemas import ComplianceCoverageResponse

router = APIRouter(prefix="/organizations/{organization_id}/compliance", tags=["compliance"])


@router.get("/coverage", response_model=ComplianceCoverageResponse)
async def get_compliance_coverage(
    context: Annotated[TenantContext, Depends(get_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    framework_code: Annotated[str | None, Query(max_length=64)] = None,
) -> ComplianceCoverageResponse:
    return await service.get_compliance_coverage(session, context, framework_code=framework_code)
