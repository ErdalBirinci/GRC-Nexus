"""Run scheduled Integration Hub syncs and Automation Engine workflows.

Operator command::

    python -m app.worker --once

The command needs DATABASE_ADMIN_URL with an RLS-bypass role to list tenants.
Every tenant operation then runs under an explicit tenant context with the
workflow or integration creator's real roles, matching the report scheduler.
"""

import argparse
import asyncio
import logging
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.core.metrics import increment_metrics
from app.core.tenant_context import (
    CurrentUser,
    TenantContext,
    set_current_tenant_setting,
    set_current_user_setting,
)
from app.modules.automations import service as automation_service
from app.modules.automations.models import AutomationWorkflow
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.integrations import service as integration_service
from app.modules.integrations.models import Integration
from app.modules.jobs.models import Job
from app.modules.jobs.schemas import JobStatus, JobType
from app.modules.jobs.service import (
    claim_next_job,
    complete_job,
    enqueue_job,
    ensure_utc,
    fail_job,
    reclaim_stale_jobs,
)
from app.modules.organizations.models import Organization

logger = logging.getLogger(__name__)

WORKER_ID_PREFIX = "worker"


class WorkerConfigError(RuntimeError):
    """Raised when required operator configuration is missing."""


@dataclass
class WorkerResult:
    enqueued: int = 0
    succeeded: int = 0
    failed: int = 0
    processed: int = 0


def _worker_id(value: str | None) -> str:
    raw = (value or f"{WORKER_ID_PREFIX}:{uuid.uuid4()}").strip()
    return raw[:100] or f"{WORKER_ID_PREFIX}:{uuid.uuid4()}"


def _safe_error(exc: BaseException) -> str:
    if isinstance(exc, AppError):
        return f"{exc.code}: {exc.message}"[:300]
    return f"Background job failed ({type(exc).__name__})."[:300]


async def _list_tenant_ids(
    admin_sessions: async_sessionmaker[AsyncSession],
) -> list[uuid.UUID]:
    async with admin_sessions() as session, session.begin():
        can_bypass_rls = await session.scalar(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
        if can_bypass_rls is not True:
            raise WorkerConfigError(
                "DATABASE_ADMIN_URL must use a role with RLS bypass (superuser or BYPASSRLS)."
            )
        return list(await session.scalars(select(Organization.id).order_by(Organization.id)))


async def _build_context(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    request_reference: str,
) -> TenantContext:
    organization = await session.get(Organization, tenant_id)
    if organization is None or organization.status != "active":
        raise RuntimeError("Organization is not active.")
    creator = (
        await session.execute(
            select(OrganizationMembership.id, OrganizationMembership.status, User)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.tenant_id == tenant_id,
                OrganizationMembership.id == membership_id,
            )
        )
    ).one_or_none()
    if creator is None:
        raise RuntimeError("Job actor membership was not found.")
    _membership_id, membership_status, user = creator
    if membership_status != "active" or user.status != "active":
        raise RuntimeError("Job actor is not active.")
    role_rows = (
        await session.execute(
            select(Role.id, Role.name)
            .join(MembershipRole, MembershipRole.role_id == Role.id)
            .where(MembershipRole.membership_id == membership_id)
            .order_by(Role.name)
        )
    ).all()
    permission_codes = (
        await session.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(MembershipRole, MembershipRole.role_id == RolePermission.role_id)
            .where(MembershipRole.membership_id == membership_id)
        )
    ).all()
    return TenantContext(
        organization_id=organization.id,
        organization_name=organization.name,
        user=CurrentUser(
            id=user.id,
            subject=user.identity_provider_subject,
            email=user.email,
            display_name=user.display_name,
        ),
        membership_id=membership_id,
        role_ids=frozenset(role_id for role_id, _name in role_rows),
        role_names=tuple(name for _role_id, name in role_rows),
        permissions=frozenset(permission_codes),
        request_id=request_reference,
    )


async def _enqueue_due_work(
    app_sessions: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    reference: datetime,
    settings: Settings,
) -> int:
    enqueued = 0
    async with app_sessions() as session, session.begin():
        await set_current_tenant_setting(session, tenant_id)
        await reclaim_stale_jobs(session, tenant_id, reference)
        integrations = list(
            await session.scalars(
                select(Integration)
                .where(
                    Integration.tenant_id == tenant_id,
                    Integration.status == "active",
                    Integration.sync_interval_minutes.is_not(None),
                    Integration.next_sync_at.is_not(None),
                    Integration.next_sync_at <= reference,
                )
                .order_by(Integration.next_sync_at, Integration.id)
                .limit(100)
                .with_for_update(skip_locked=True)
            )
        )
        for integration in integrations:
            interval = integration.sync_interval_minutes
            if interval is None:
                continue
            await enqueue_job(
                session,
                tenant_id,
                JobType.INTEGRATION_SYNC,
                {
                    "integration_id": str(integration.id),
                    "actor_membership_id": str(integration.created_by_membership_id),
                },
                available_at=reference,
                max_attempts=settings.job_max_attempts,
            )
            integration.next_sync_at = reference + timedelta(minutes=interval)
            enqueued += 1

        workflows = list(
            await session.scalars(
                select(AutomationWorkflow)
                .where(
                    AutomationWorkflow.tenant_id == tenant_id,
                    AutomationWorkflow.status == "active",
                    AutomationWorkflow.trigger_type == "scheduled",
                    AutomationWorkflow.schedule_interval_minutes.is_not(None),
                    AutomationWorkflow.next_run_at.is_not(None),
                    AutomationWorkflow.next_run_at <= reference,
                )
                .order_by(AutomationWorkflow.next_run_at, AutomationWorkflow.id)
                .limit(100)
                .with_for_update(skip_locked=True)
            )
        )
        for workflow in workflows:
            interval = workflow.schedule_interval_minutes
            if interval is None:
                continue
            await enqueue_job(
                session,
                tenant_id,
                JobType.AUTOMATION_WORKFLOW,
                {
                    "workflow_id": str(workflow.id),
                    "actor_membership_id": str(workflow.created_by_membership_id),
                },
                available_at=reference,
                max_attempts=settings.job_max_attempts,
            )
            workflow.next_run_at = reference + timedelta(minutes=interval)
            enqueued += 1
    return enqueued


async def _mark_job(
    app_sessions: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    worker_id: str,
    *,
    error: str | None,
    reference: datetime,
) -> bool:
    async with app_sessions() as session, session.begin():
        await set_current_tenant_setting(session, tenant_id)
        job = await session.scalar(
            select(Job)
            .where(
                Job.tenant_id == tenant_id,
                Job.id == job_id,
                Job.status == JobStatus.RUNNING.value,
                Job.locked_by == worker_id[:100],
            )
            .with_for_update()
        )
        if job is None:
            return False
        if error is None:
            await complete_job(session, job, reference)
        else:
            metrics = {"job_failures_total": 1}
            if job.job_type == JobType.AUTOMATION_WORKFLOW.value:
                metrics["automation_run_failures_total"] = 1
            await increment_metrics(session, metrics)
            await fail_job(session, job, error, reference)
        return True


async def _execute_job(
    app_sessions: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    job_type: str,
    payload: dict[str, object],
    job_id: uuid.UUID,
    settings: Settings,
) -> str | None:
    """Execute one claimed job. Return a safe error message on failure."""

    async with app_sessions() as session:
        try:
            await set_current_tenant_setting(session, tenant_id)
            raw_actor = payload.get("actor_membership_id")
            if not isinstance(raw_actor, str):
                raise ValueError("Job actor membership is missing.")
            membership_id = uuid.UUID(raw_actor)
            context = await _build_context(session, tenant_id, membership_id, f"job:{job_id}")
            await set_current_user_setting(session, context.user.id)
            if job_type == JobType.INTEGRATION_SYNC.value:
                raw_integration = payload.get("integration_id")
                if not isinstance(raw_integration, str):
                    raise ValueError("Integration job target is missing.")
                await integration_service.run_sync(
                    session,
                    context,
                    uuid.UUID(raw_integration),
                    settings=settings,
                    trigger="scheduled",
                )
            elif job_type == JobType.AUTOMATION_WORKFLOW.value:
                raw_workflow = payload.get("workflow_id")
                if not isinstance(raw_workflow, str):
                    raise ValueError("Workflow job target is missing.")
                await automation_service.run_scheduled_workflow(
                    session, context, uuid.UUID(raw_workflow)
                )
            else:
                raise ValueError("Unsupported job type.")
            await session.commit()
            return None
        except Exception as exc:  # noqa: BLE001 - one job failure must not stop the batch
            await session.rollback()
            logger.warning(
                "Background job failed: job=%s type=%s error=%s",
                job_id,
                job_type,
                type(exc).__name__,
            )
            return _safe_error(exc)


async def _process_tenant_jobs(
    app_sessions: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    worker_id: str,
    reference: datetime,
    settings: Settings,
    result: WorkerResult,
) -> None:
    processed_for_tenant = 0
    while processed_for_tenant < settings.worker_batch_size:
        async with app_sessions() as session, session.begin():
            await set_current_tenant_setting(session, tenant_id)
            job = await claim_next_job(session, tenant_id, worker_id, reference)
            if job is None:
                return
            job_id = job.id
            job_type = job.job_type
            payload = dict(job.payload)
        processed_for_tenant += 1
        result.processed += 1
        error = await _execute_job(app_sessions, tenant_id, job_type, payload, job_id, settings)
        marked = await _mark_job(
            app_sessions,
            tenant_id,
            job_id,
            worker_id,
            error=error,
            reference=reference,
        )
        if not marked:
            logger.warning("Background job lease was lost: job=%s", job_id)
        if error is None:
            result.succeeded += 1
        else:
            result.failed += 1


async def run_due_work(
    app_sessions: async_sessionmaker[AsyncSession],
    admin_sessions: async_sessionmaker[AsyncSession],
    *,
    settings: Settings,
    now: datetime | None = None,
    worker_id: str | None = None,
) -> WorkerResult:
    reference = ensure_utc(now or datetime.now(UTC))
    owner = _worker_id(worker_id)
    result = WorkerResult()
    for tenant_id in await _list_tenant_ids(admin_sessions):
        result.enqueued += await _enqueue_due_work(app_sessions, tenant_id, reference, settings)
        await _process_tenant_jobs(app_sessions, tenant_id, owner, reference, settings, result)
    return result


async def _run(settings: Settings, *, once: bool) -> WorkerResult | None:
    if not settings.database_admin_url:
        raise WorkerConfigError("DATABASE_ADMIN_URL is required for background jobs.")
    admin_engine = create_engine(settings, admin=True)
    app_engine = create_engine(settings)
    admin_sessions = create_session_factory(admin_engine)
    app_sessions = create_session_factory(app_engine)
    try:
        if once:
            return await run_due_work(app_sessions, admin_sessions, settings=settings)
        while True:
            try:
                result = await run_due_work(app_sessions, admin_sessions, settings=settings)
                if result.enqueued or result.processed:
                    logger.info(
                        "Worker poll complete: enqueued=%s processed=%s succeeded=%s failed=%s",
                        result.enqueued,
                        result.processed,
                        result.succeeded,
                        result.failed,
                    )
            except SQLAlchemyError:
                logger.exception("Worker poll failed with a database error.")
            await asyncio.sleep(settings.worker_poll_interval_seconds)
    finally:
        await app_engine.dispose()
        await admin_engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run due Integration Hub and Automation jobs.")
    parser.add_argument("--once", action="store_true", help="Run one poll and exit.")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        configure_logging(settings.log_level)
        result = asyncio.run(_run(settings, once=args.once))
    except ValidationError:
        print("Worker failed: invalid configuration. Check the API settings.", file=sys.stderr)
        return 1
    except WorkerConfigError as exc:
        print(f"Worker failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Worker failed: database error ({type(exc).__name__}). "
            "Check DATABASE_ADMIN_URL and that the migrations are applied.",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 0
    if result is not None:
        print(
            f"Worker poll complete: enqueued={result.enqueued} processed={result.processed} "
            f"succeeded={result.succeeded} failed={result.failed}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
