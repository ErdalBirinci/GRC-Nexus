"""Durable job queue API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.tenant_context import TenantContext
from app.modules.jobs import service
from app.modules.jobs.dependencies import get_jobs_tenant_context
from app.modules.jobs.schemas import JobListResponse, JobStatus, JobType

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=JobListResponse)
async def list_jobs(
    context: Annotated[TenantContext, Depends(get_jobs_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_session)],
    status: JobStatus | None = None,
    job_type: JobType | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobListResponse:
    return await service.list_jobs(
        session,
        context,
        status=status,
        job_type=job_type,
        limit=limit,
        offset=offset,
    )
