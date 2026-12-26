"""Durable job queue service and scheduling helpers."""

import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.jobs.models import Job
from app.modules.jobs.schemas import JobListResponse, JobRead, JobStatus, JobType

JOB_RETRY_BASE_SECONDS = 30
JOB_RETRY_MAX_SECONDS = 3600
JOB_LOCK_LEASE_SECONDS = 300
_MAX_PAYLOAD_KEYS = 20
_FORBIDDEN_PAYLOAD_KEY_PARTS = (
    "secret",
    "token",
    "password",
    "credential",
    "api_key",
    "apikey",
    "authorization",
    "bearer",
)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def retry_delay_seconds(attempts: int) -> int:
    """Return exponential backoff for an already claimed attempt count."""

    exponent = max(0, min(attempts - 1, 16))
    delay = JOB_RETRY_BASE_SECONDS * (1 << exponent)
    return int(min(JOB_RETRY_MAX_SECONDS, delay))


def _clip_error(error: str) -> str:
    cleaned = " ".join(error.split()).strip()
    return (cleaned or "Background job failed.")[:300]


def _validate_payload(payload: dict[str, Any]) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise ValueError("Job payload must be an object.")
    if len(payload) > _MAX_PAYLOAD_KEYS:
        raise ValueError("Job payload has too many fields.")
    clean: dict[str, object] = {}
    for raw_key, value in payload.items():
        if not isinstance(raw_key, str) or not raw_key or len(raw_key) > 64:
            raise ValueError("Job payload field names must be short strings.")
        lowered = raw_key.lower()
        if any(part in lowered for part in _FORBIDDEN_PAYLOAD_KEY_PARTS):
            raise ValueError("Job payload must not contain credential fields.")
        if value is None or isinstance(value, bool):
            clean[raw_key] = value
        elif isinstance(value, int):
            if not -(2**63) <= value < 2**63:
                raise ValueError("Job payload integer value is out of range.")
            clean[raw_key] = value
        elif isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("Job payload number must be finite.")
            clean[raw_key] = value
        elif isinstance(value, str):
            if len(value) > 500:
                raise ValueError("Job payload string value is too long.")
            clean[raw_key] = value
        else:
            raise ValueError("Job payload values must be scalar.")
    return clean


def _parse_job_type(value: JobType | str) -> str:
    try:
        return JobType(value).value
    except ValueError:
        raise ValueError("Unsupported job type.") from None


async def enqueue_job(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    job_type: JobType | str,
    payload: dict[str, Any],
    *,
    available_at: datetime | None = None,
    max_attempts: int = 5,
) -> Job:
    """Add one durable job in the caller's transaction."""

    if max_attempts < 1 or max_attempts > 20:
        raise ValueError("max_attempts must be between 1 and 20.")
    job = Job(
        tenant_id=tenant_id,
        job_type=_parse_job_type(job_type),
        payload=_validate_payload(payload),
        status=JobStatus.QUEUED.value,
        attempts=0,
        max_attempts=max_attempts,
        available_at=ensure_utc(available_at or datetime.now(UTC)),
    )
    session.add(job)
    await session.flush()
    return job


async def claim_next_job(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    worker_id: str,
    now: datetime | None = None,
) -> Job | None:
    """Lease the next due queued job for one tenant."""

    reference = ensure_utc(now or datetime.now(UTC))
    job = await session.scalar(
        select(Job)
        .where(
            Job.tenant_id == tenant_id,
            Job.status == JobStatus.QUEUED.value,
            Job.available_at <= reference,
            Job.attempts < Job.max_attempts,
        )
        .order_by(Job.available_at, Job.created_at, Job.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if job is None:
        return None
    job.status = JobStatus.RUNNING.value
    job.locked_at = reference
    job.locked_by = worker_id[:100]
    job.attempts += 1
    job.updated_at = reference
    await session.flush()
    return job


async def complete_job(session: AsyncSession, job: Job, now: datetime | None = None) -> Job:
    reference = ensure_utc(now or datetime.now(UTC))
    job.status = JobStatus.COMPLETED.value
    job.finished_at = reference
    job.locked_at = None
    job.locked_by = None
    job.last_error = None
    job.updated_at = reference
    await session.flush()
    return job


async def fail_job(session: AsyncSession, job: Job, error: str, now: datetime | None = None) -> Job:
    reference = ensure_utc(now or datetime.now(UTC))
    message = _clip_error(error)
    job.last_error = message
    job.locked_at = None
    job.locked_by = None
    job.updated_at = reference
    if job.attempts >= job.max_attempts:
        job.status = JobStatus.FAILED.value
        job.finished_at = reference
    else:
        job.status = JobStatus.QUEUED.value
        job.available_at = reference + timedelta(seconds=retry_delay_seconds(job.attempts))
        job.finished_at = None
    await session.flush()
    return job


async def reclaim_stale_jobs(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    now: datetime | None = None,
    *,
    lease_seconds: int = JOB_LOCK_LEASE_SECONDS,
) -> int:
    """Return expired running leases to the queue or mark them failed."""

    reference = ensure_utc(now or datetime.now(UTC))
    cutoff = reference - timedelta(seconds=lease_seconds)
    jobs = list(
        await session.scalars(
            select(Job)
            .where(
                Job.tenant_id == tenant_id,
                Job.status == JobStatus.RUNNING.value,
                Job.locked_at.is_not(None),
                Job.locked_at <= cutoff,
            )
            .with_for_update(skip_locked=True)
        )
    )
    for job in jobs:
        job.locked_at = None
        job.locked_by = None
        job.last_error = _clip_error("Worker lease expired.")
        job.updated_at = reference
        if job.attempts >= job.max_attempts:
            job.status = JobStatus.FAILED.value
            job.finished_at = reference
        else:
            job.status = JobStatus.QUEUED.value
            job.available_at = reference
            job.finished_at = None
    if jobs:
        await session.flush()
    return len(jobs)


async def list_jobs(
    session: AsyncSession,
    context: TenantContext,
    *,
    status: JobStatus | None = None,
    job_type: JobType | None = None,
    limit: int = 50,
    offset: int = 0,
) -> JobListResponse:
    context.require(PermissionCode.AUTOMATION_READ)
    conditions = [Job.tenant_id == context.organization_id]
    if status is not None:
        conditions.append(Job.status == status.value)
    if job_type is not None:
        conditions.append(Job.job_type == job_type.value)
    total = await session.scalar(select(func.count()).select_from(Job).where(*conditions)) or 0
    rows = list(
        await session.scalars(
            select(Job)
            .where(*conditions)
            .order_by(Job.created_at.desc(), Job.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return JobListResponse(
        items=[
            JobRead(
                id=job.id,
                job_type=JobType(job.job_type),
                status=JobStatus(job.status),
                attempts=job.attempts,
                max_attempts=job.max_attempts,
                available_at=job.available_at,
                locked_at=job.locked_at,
                last_error=job.last_error,
                finished_at=job.finished_at,
                created_at=job.created_at,
                updated_at=job.updated_at,
            )
            for job in rows
        ],
        total=int(total),
        limit=limit,
        offset=offset,
    )
