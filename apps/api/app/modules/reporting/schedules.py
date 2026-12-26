"""Tenant-scoped scheduled report management and export generation."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext
from app.modules.reporting.dashboard import get_dashboard
from app.modules.reporting.exports import export_dashboard_summary_csv, export_report_csv
from app.modules.reporting.models import ReportSchedule
from app.modules.reporting.pdf import dashboard_row_count, render_dashboard_pdf
from app.modules.reporting.schemas import (
    ReportExportName,
    ReportScheduleCadence,
    ReportScheduleCreate,
    ReportScheduleFormat,
    ReportScheduleReportType,
    ReportScheduleUpdate,
    validate_schedule_combination,
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def compute_next_run_at(cadence: str, hour_utc: int, after: datetime) -> datetime:
    """Compute the next scheduled UTC run time strictly after ``after``.

    Daily runs at hour_utc every day; weekly runs on Monday; monthly runs on day 1.
    """

    if not 0 <= hour_utc <= 23:
        raise ValueError("hour_utc must be between 0 and 23.")
    cadence_value = ReportScheduleCadence(cadence)
    reference = _as_utc(after)

    if cadence_value is ReportScheduleCadence.DAILY:
        candidate = reference.replace(hour=hour_utc, minute=0, second=0, microsecond=0)
        if candidate <= reference:
            candidate += timedelta(days=1)
        return candidate

    if cadence_value is ReportScheduleCadence.WEEKLY:
        days_until_monday = (0 - reference.weekday()) % 7
        monday = (reference + timedelta(days=days_until_monday)).date()
        candidate = datetime(monday.year, monday.month, monday.day, hour_utc, tzinfo=UTC)
        if candidate <= reference:
            candidate += timedelta(days=7)
        return candidate

    candidate = reference.replace(day=1, hour=hour_utc, minute=0, second=0, microsecond=0)
    if candidate <= reference:
        if reference.month == 12:
            candidate = candidate.replace(year=reference.year + 1, month=1)
        else:
            candidate = candidate.replace(month=reference.month + 1)
    return candidate


def _require_combination(report_type: str, output_format: str) -> None:
    try:
        validate_schedule_combination(
            ReportScheduleReportType(report_type), ReportScheduleFormat(output_format)
        )
    except ValueError as exc:
        raise AppError(422, "validation_error", str(exc)) from None


async def _get_schedule(
    session: AsyncSession, context: TenantContext, schedule_id: uuid.UUID
) -> ReportSchedule:
    schedule = await session.scalar(
        select(ReportSchedule).where(
            ReportSchedule.tenant_id == context.organization_id,
            ReportSchedule.id == schedule_id,
        )
    )
    if schedule is None:
        raise AppError(404, "not_found", "The requested report schedule was not found.")
    return schedule


async def list_report_schedules(
    session: AsyncSession, context: TenantContext
) -> list[ReportSchedule]:
    context.require(PermissionCode.REPORT_SCHEDULE)
    return list(
        await session.scalars(
            select(ReportSchedule)
            .where(ReportSchedule.tenant_id == context.organization_id)
            .order_by(ReportSchedule.name, ReportSchedule.id)
        )
    )


async def create_report_schedule(
    session: AsyncSession,
    context: TenantContext,
    payload: ReportScheduleCreate,
    *,
    now: datetime | None = None,
) -> ReportSchedule:
    context.require(PermissionCode.REPORT_SCHEDULE)
    _require_combination(payload.report_type.value, payload.format.value)
    current_time = _as_utc(now or datetime.now(UTC))
    schedule = ReportSchedule(
        tenant_id=context.organization_id,
        name=payload.name,
        report_type=payload.report_type.value,
        format=payload.format.value,
        cadence=payload.cadence.value,
        hour_utc=payload.hour_utc,
        enabled=payload.enabled,
        next_run_at=compute_next_run_at(payload.cadence.value, payload.hour_utc, current_time),
        created_by_membership_id=context.membership_id,
    )
    session.add(schedule)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A report schedule with this name already exists."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.REPORT_SCHEDULE_CREATED,
        entity_type="report_schedule",
        entity_id=schedule.id,
        metadata={
            "operation": "schedule_created",
            "schedule_name": schedule.name,
            "report_type": schedule.report_type,
            "report_format": schedule.format,
            "cadence": schedule.cadence,
        },
    )
    await session.refresh(schedule)
    await session.commit()
    return schedule


async def update_report_schedule(
    session: AsyncSession,
    context: TenantContext,
    schedule_id: uuid.UUID,
    payload: ReportScheduleUpdate,
    *,
    now: datetime | None = None,
) -> ReportSchedule:
    context.require(PermissionCode.REPORT_SCHEDULE)
    schedule = await _get_schedule(session, context, schedule_id)
    fields = payload.model_fields_set
    if not fields:
        raise AppError(422, "validation_error", "At least one schedule field is required.")
    current_time = _as_utc(now or datetime.now(UTC))

    for required_field in ("name", "report_type", "format", "cadence", "hour_utc", "enabled"):
        if required_field in fields and getattr(payload, required_field) is None:
            raise AppError(422, "validation_error", f"The {required_field} field must not be null.")

    new_report_type = (
        payload.report_type.value if payload.report_type is not None else schedule.report_type
    )
    new_format = payload.format.value if payload.format is not None else schedule.format
    _require_combination(new_report_type, new_format)

    reschedule = False
    if payload.name is not None and payload.name != schedule.name:
        schedule.name = payload.name
    if payload.report_type is not None and payload.report_type.value != schedule.report_type:
        schedule.report_type = payload.report_type.value
    if payload.format is not None and payload.format.value != schedule.format:
        schedule.format = payload.format.value
    if payload.cadence is not None and payload.cadence.value != schedule.cadence:
        schedule.cadence = payload.cadence.value
        reschedule = True
    if payload.hour_utc is not None and payload.hour_utc != schedule.hour_utc:
        schedule.hour_utc = payload.hour_utc
        reschedule = True
    if payload.enabled is not None and payload.enabled != schedule.enabled:
        schedule.enabled = payload.enabled
        if payload.enabled and schedule.next_run_at <= current_time:
            reschedule = True

    if reschedule:
        schedule.next_run_at = compute_next_run_at(
            schedule.cadence, schedule.hour_utc, current_time
        )

    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A report schedule with this name already exists."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.REPORT_SCHEDULE_UPDATED,
        entity_type="report_schedule",
        entity_id=schedule.id,
        metadata={
            "operation": "schedule_updated",
            "schedule_name": schedule.name,
            "report_type": schedule.report_type,
            "report_format": schedule.format,
            "cadence": schedule.cadence,
            "enabled": schedule.enabled,
        },
    )
    await session.refresh(schedule)
    await session.commit()
    return schedule


async def delete_report_schedule(
    session: AsyncSession, context: TenantContext, schedule_id: uuid.UUID
) -> None:
    context.require(PermissionCode.REPORT_SCHEDULE)
    schedule = await _get_schedule(session, context, schedule_id)
    schedule_name = schedule.name
    await session.delete(schedule)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.REPORT_SCHEDULE_DELETED,
        entity_type="report_schedule",
        entity_id=schedule_id,
        metadata={"operation": "schedule_deleted", "schedule_name": schedule_name},
    )
    await session.commit()


def count_csv_rows(content: str) -> int:
    rows = list(csv.reader(io.StringIO(content)))
    return max(0, len(rows) - 1)


async def generate_scheduled_export(
    session: AsyncSession, context: TenantContext, schedule: ReportSchedule
) -> tuple[bytes, str, str, int]:
    """Return ``(content, extension, media_type, row_count)`` for one schedule."""

    if schedule.format == ReportScheduleFormat.PDF.value:
        dashboard = await get_dashboard(session, context, window_days=30)
        content = render_dashboard_pdf(
            dashboard,
            organization_name=context.organization_name,
            generated_by=context.user.display_name,
        )
        return content, "pdf", "application/pdf", dashboard_row_count(dashboard)

    if schedule.report_type == ReportScheduleReportType.DASHBOARD.value:
        dashboard = await get_dashboard(session, context, window_days=30)
        csv_text = export_dashboard_summary_csv(dashboard)
        return csv_text.encode("utf-8"), "csv", "text/csv; charset=utf-8", count_csv_rows(csv_text)

    csv_text = await export_report_csv(
        session,
        context,
        report_name=ReportExportName(schedule.report_type),
        commit=False,
        record_audit=False,
    )
    return csv_text.encode("utf-8"), "csv", "text/csv; charset=utf-8", count_csv_rows(csv_text)
