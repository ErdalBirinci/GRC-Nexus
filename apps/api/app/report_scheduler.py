"""Run due scheduled report exports across tenants.

Operator command::

    python -m app.report_scheduler

The command needs DATABASE_ADMIN_URL and writes files under REPORT_EXPORT_DIR
(default: ./var/report-schedules). It never loads synthetic seed data.

After each successful export the scheduler emails a short plain-text summary to the
schedule creator when email delivery is enabled (SMTP_HOST and EMAIL_FROM from the
API settings). Set REPORT_EMAIL_DELIVERY_ENABLED=false to skip email delivery. A
missing or failing relay never discards the export: the run is recorded with
``email_status`` set to ``skipped``, ``sent`` or ``failed``.
"""

import asyncio
import html
import logging
import os
import re
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditAction, record_audit_event
from app.core.config import Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.core.email import EmailSender, OutboundEmail, SmtpEmailSender
from app.core.logging import configure_logging
from app.core.tenant_context import CurrentUser, TenantContext, set_current_tenant_setting
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.organizations.models import Organization
from app.modules.reporting.models import ReportSchedule, ReportScheduleRun
from app.modules.reporting.schedules import compute_next_run_at, generate_scheduled_export

logger = logging.getLogger(__name__)

DEFAULT_EXPORT_DIR = "./var/report-schedules"
_FILENAME_UNSAFE = re.compile(r"[^a-z0-9]+")


class SchedulerConfigError(RuntimeError):
    """Raised when required operator configuration is missing."""


@dataclass
class SchedulerResult:
    processed: int = 0
    succeeded: int = 0
    failed: int = 0


def export_directory_from_env() -> Path:
    raw = os.environ.get("REPORT_EXPORT_DIR", "").strip()
    return Path(raw or DEFAULT_EXPORT_DIR).expanduser()


def build_export_filename(schedule_name: str, started_at: datetime, extension: str) -> str:
    if extension not in {"csv", "pdf"}:
        raise ValueError("Unsupported report export extension.")
    slug = _FILENAME_UNSAFE.sub("-", schedule_name.lower()).strip("-")[:48] or "report"
    timestamp = started_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}-{slug}.{extension}"


def export_file_path(
    export_dir: Path, tenant_id: uuid.UUID, schedule_id: uuid.UUID, filename: str
) -> Path:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError("Unsafe report export filename.")
    return export_dir / str(tenant_id) / str(schedule_id) / filename


def report_email_delivery_enabled() -> bool:
    raw = os.environ.get("REPORT_EMAIL_DELIVERY_ENABLED", "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def build_report_email(
    context: TenantContext,
    schedule: ReportSchedule,
    *,
    filename: str,
    row_count: int,
) -> OutboundEmail:
    """Build the plain summary email sent to the schedule creator after an export."""

    recipient = context.user.email
    report_type = schedule.report_type.replace("_", " ")
    lines = [
        f"Hello {context.user.display_name},",
        "",
        f'The scheduled report "{schedule.name}" was generated for '
        f"{context.organization_name}.",
        "",
        f"Report type: {report_type}",
        f"Format: {schedule.format.upper()}",
        f"Rows: {row_count}",
        f"File: {filename}",
        "",
        "The export file stays on the GRC Nexus server. This message does not attach it.",
        "",
        "Synthetic demo data only. Do not use for real company data.",
    ]
    text_body = "\n".join(lines)
    html_body = "<br>".join(html.escape(line) for line in lines)
    return OutboundEmail(
        recipient=recipient,
        subject=f"GRC Nexus scheduled report: {schedule.name}",
        text_body=text_body,
        html_body=f"<p>{html_body}</p>",
        headers=(("X-Data-Classification", "synthetic-demo"),),
    )


async def _deliver_report_email(
    email_sender: EmailSender | None,
    context: TenantContext,
    schedule: ReportSchedule,
    *,
    filename: str,
    row_count: int,
    schedule_id: uuid.UUID,
) -> str:
    """Send the report email and return ``skipped``, ``sent`` or ``failed``."""

    if email_sender is None:
        return "skipped"
    message = build_report_email(context, schedule, filename=filename, row_count=row_count)
    try:
        await email_sender.send(message)
    except Exception:  # noqa: BLE001 - email failure must not discard the export
        logger.warning(
            "Scheduled report email delivery failed: schedule=%s", schedule_id
        )
        return "failed"
    return "sent"


def write_export_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def _error_code(exc: BaseException) -> str:
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return code[:64]
    return type(exc).__name__[:64]


async def _list_tenant_ids(
    session_factory: async_sessionmaker[AsyncSession],
) -> list[uuid.UUID]:
    """List tenants through an admin role that can bypass RLS.

    Processing below always switches to an explicit tenant context.
    """

    async with session_factory() as session, session.begin():
        can_bypass_rls = await session.scalar(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
        if can_bypass_rls is not True:
            raise SchedulerConfigError(
                "DATABASE_ADMIN_URL must use a role with RLS bypass (superuser or BYPASSRLS)."
            )
        return list(await session.scalars(select(Organization.id).order_by(Organization.id)))


async def _due_schedule_ids(
    session_factory: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    now: datetime,
) -> list[uuid.UUID]:
    async with session_factory() as session, session.begin():
        await set_current_tenant_setting(session, tenant_id)
        return list(
            await session.scalars(
                select(ReportSchedule.id)
                .where(
                    ReportSchedule.tenant_id == tenant_id,
                    ReportSchedule.enabled.is_(True),
                    ReportSchedule.next_run_at <= now,
                )
                .order_by(ReportSchedule.next_run_at, ReportSchedule.id)
            )
        )


async def _build_context(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    schedule: ReportSchedule,
    run_reference: str,
    *,
    require_active: bool = True,
) -> TenantContext:
    organization = await session.get(Organization, tenant_id)
    if organization is None or (require_active and organization.status != "active"):
        raise RuntimeError("Organization is not active.")
    creator = (
        await session.execute(
            select(OrganizationMembership.id, OrganizationMembership.status, User)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.tenant_id == tenant_id,
                OrganizationMembership.id == schedule.created_by_membership_id,
            )
        )
    ).one_or_none()
    if creator is None:
        raise RuntimeError("Schedule creator membership was not found.")
    _membership_id, membership_status, user = creator
    if require_active and (membership_status != "active" or user.status != "active"):
        raise RuntimeError("Schedule creator is not active.")
    role_rows = (
        await session.execute(
            select(Role.id, Role.name)
            .join(MembershipRole, MembershipRole.role_id == Role.id)
            .where(MembershipRole.membership_id == schedule.created_by_membership_id)
            .order_by(Role.name)
        )
    ).all()
    permission_codes = (
        await session.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(MembershipRole, MembershipRole.role_id == RolePermission.role_id)
            .where(MembershipRole.membership_id == schedule.created_by_membership_id)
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
        membership_id=schedule.created_by_membership_id,
        role_ids=frozenset(role_id for role_id, _name in role_rows),
        role_names=tuple(name for _role_id, name in role_rows),
        permissions=frozenset(permission_codes),
        request_id=run_reference,
    )


async def _record_failed_run(
    session_factory: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    schedule_id: uuid.UUID,
    run_now: datetime,
    error_code: str,
) -> None:
    async with session_factory() as session, session.begin():
        await set_current_tenant_setting(session, tenant_id)
        schedule = await session.scalar(
            select(ReportSchedule)
            .where(
                ReportSchedule.tenant_id == tenant_id,
                ReportSchedule.id == schedule_id,
            )
            .with_for_update()
        )
        if schedule is None:
            return
        session.add(
            ReportScheduleRun(
                tenant_id=tenant_id,
                schedule_id=schedule.id,
                status="failed",
                format=schedule.format,
                row_count=0,
                error_code=error_code,
                started_at=run_now,
                finished_at=run_now,
            )
        )
        schedule.last_run_at = run_now
        schedule.next_run_at = compute_next_run_at(schedule.cadence, schedule.hour_utc, run_now)
        context = await _build_context(
            session, tenant_id, schedule, f"run:{uuid.uuid4()}", require_active=False
        )
        await record_audit_event(
            session,
            context=context,
            action=AuditAction.REPORT_SCHEDULE_RUN_FAILED,
            entity_type="report_schedule",
            entity_id=schedule.id,
            metadata={
                "operation": "schedule_run_failed",
                "schedule_name": schedule.name,
                "report_type": schedule.report_type,
                "report_format": schedule.format,
                "error_code": error_code,
            },
        )
        await session.flush()


async def _run_schedule(
    session_factory: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    schedule_id: uuid.UUID,
    *,
    export_dir: Path,
    run_now: datetime,
    email_sender: EmailSender | None = None,
) -> bool | None:
    """Run one schedule. Return True/False for success/failure, None when skipped."""

    written_path: Path | None = None
    try:
        async with session_factory() as session, session.begin():
            await set_current_tenant_setting(session, tenant_id)
            schedule = await session.scalar(
                select(ReportSchedule)
                .where(
                    ReportSchedule.tenant_id == tenant_id,
                    ReportSchedule.id == schedule_id,
                    ReportSchedule.enabled.is_(True),
                    ReportSchedule.next_run_at <= run_now,
                )
                .with_for_update()
            )
            if schedule is None:
                return None
            context = await _build_context(session, tenant_id, schedule, f"run:{uuid.uuid4()}")
            content, extension, _media_type, row_count = await generate_scheduled_export(
                session, context, schedule
            )
            filename = build_export_filename(schedule.name, run_now, extension)
            path = export_file_path(export_dir, tenant_id, schedule.id, filename)
            write_export_file(path, content)
            written_path = path
            session.add(
                ReportScheduleRun(
                    tenant_id=tenant_id,
                    schedule_id=schedule.id,
                    status="success",
                    format=schedule.format,
                    row_count=row_count,
                    error_code=None,
                    started_at=run_now,
                    finished_at=run_now,
                )
            )
            schedule.last_run_at = run_now
            schedule.next_run_at = compute_next_run_at(schedule.cadence, schedule.hour_utc, run_now)
            email_status = await _deliver_report_email(
                email_sender,
                context,
                schedule,
                filename=filename,
                row_count=row_count,
                schedule_id=schedule.id,
            )
            await record_audit_event(
                session,
                context=context,
                action=AuditAction.REPORT_SCHEDULE_RUN_SUCCEEDED,
                entity_type="report_schedule",
                entity_id=schedule.id,
                metadata={
                    "operation": "schedule_run_succeeded",
                    "schedule_name": schedule.name,
                    "report_type": schedule.report_type,
                    "report_format": schedule.format,
                    "row_count": row_count,
                    "email_status": email_status,
                },
            )
            await session.flush()
            logger.info(
                "Scheduled report export succeeded: schedule=%s rows=%s path=%s email_status=%s",
                schedule.id,
                row_count,
                path,
                email_status,
            )
            return True
    except Exception as exc:  # noqa: BLE001 - one failed export must not stop the batch
        if written_path is not None:
            written_path.unlink(missing_ok=True)
        error_code = _error_code(exc)
        logger.warning(
            "Scheduled report export failed: schedule=%s error_code=%s",
            schedule_id,
            error_code,
        )
        try:
            await _record_failed_run(session_factory, tenant_id, schedule_id, run_now, error_code)
        except Exception:  # noqa: BLE001 - keep processing remaining schedules
            logger.exception(
                "Could not persist failed scheduled report run: schedule=%s", schedule_id
            )
        return False


async def run_due_schedules(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    export_dir: Path,
    now: datetime | None = None,
    email_sender: EmailSender | None = None,
) -> SchedulerResult:
    reference = now or datetime.now(UTC)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=UTC)
    else:
        reference = reference.astimezone(UTC)

    result = SchedulerResult()
    tenant_ids = await _list_tenant_ids(session_factory)
    for tenant_id in tenant_ids:
        for schedule_id in await _due_schedule_ids(session_factory, tenant_id, reference):
            outcome = await _run_schedule(
                session_factory,
                tenant_id,
                schedule_id,
                export_dir=export_dir,
                run_now=reference,
                email_sender=email_sender,
            )
            if outcome is None:
                continue
            result.processed += 1
            if outcome:
                result.succeeded += 1
            else:
                result.failed += 1
    return result


async def _run(settings: Settings) -> SchedulerResult:
    if not settings.database_admin_url:
        raise SchedulerConfigError("DATABASE_ADMIN_URL is required for scheduled reporting.")
    engine = create_engine(settings, admin=True)
    email_sender: EmailSender | None = None
    if report_email_delivery_enabled() and settings.smtp_host.strip():
        email_sender = SmtpEmailSender(settings)
    try:
        return await run_due_schedules(
            create_session_factory(engine),
            export_dir=export_directory_from_env(),
            email_sender=email_sender,
        )
    finally:
        if email_sender is not None:
            await email_sender.aclose()
        await engine.dispose()


def main() -> int:
    try:
        settings = get_settings()
        configure_logging(settings.log_level)
        result = asyncio.run(_run(settings))
    except ValidationError:
        print("Scheduler failed: invalid configuration. Check the API settings.", file=sys.stderr)
        return 1
    except SchedulerConfigError as exc:
        print(f"Scheduler failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Scheduler failed: database error ({type(exc).__name__}). "
            "Check DATABASE_ADMIN_URL and that the migrations are applied.",
            file=sys.stderr,
        )
        return 1
    print(
        f"Scheduled report run complete: processed={result.processed} "
        f"succeeded={result.succeeded} failed={result.failed}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
