"""Tenant-scoped remediation SLA scanning and escalation services."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import cast

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_audit_event
from app.core.errors import AppError
from app.core.metrics import increment_metrics
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext, restore_tenant_context
from app.modules.audits.models import Action
from app.modules.identity.models import OrganizationMembership, User
from app.modules.notifications.service import create_notification
from app.modules.privacy.models import DataSubjectRequest, Dpia, ProcessingActivity
from app.modules.remediation.models import RemediationEscalation
from app.modules.remediation.schemas import (
    EscalationListResponse,
    EscalationRead,
    EscalationSeverity,
    EscalationSourceType,
    EscalationStatus,
    EscalationUpdate,
)
from app.modules.vendors.models import Vendor

CLOSED_ACTION_STATUSES = ("completed", "cancelled")
CLOSED_DSR_STATUSES = ("completed", "rejected", "withdrawn")
CLOSED_DPIA_STATUSES = ("approved", "rejected")
CLOSED_ACTIVITY_STATUSES = ("active", "under_review")


class RemediationAuditAction(StrEnum):
    """Audit action names for remediation escalations."""

    ESCALATED = "remediation.escalated"
    RESOLVED = "remediation.resolved"


@dataclass(frozen=True)
class OverdueCandidate:
    source_type: EscalationSourceType
    source_id: uuid.UUID
    source_reference: str
    title: str
    due_on: date
    owner_membership_id: uuid.UUID | None
    severity: EscalationSeverity


def deadline_severity(days_overdue: int) -> EscalationSeverity:
    """Map overdue age to a deterministic escalation severity."""

    if days_overdue >= 14:
        return EscalationSeverity.CRITICAL
    if days_overdue >= 7:
        return EscalationSeverity.HIGH
    if days_overdue >= 2:
        return EscalationSeverity.MEDIUM
    return EscalationSeverity.LOW


def _dsr_severity(days_overdue: int) -> EscalationSeverity:
    if days_overdue >= 7:
        return EscalationSeverity.CRITICAL
    if days_overdue >= 3:
        return EscalationSeverity.HIGH
    return EscalationSeverity.MEDIUM


def _vendor_severity(criticality: str) -> EscalationSeverity:
    try:
        return EscalationSeverity(criticality)
    except ValueError:
        return EscalationSeverity.MEDIUM


def _link_path(source_type: EscalationSourceType) -> str:
    if source_type is EscalationSourceType.ACTION:
        return "/actions"
    if source_type is EscalationSourceType.VENDOR_REVIEW:
        return "/vendors"
    return "/privacy"


async def _overdue_candidates(
    session: AsyncSession, tenant_id: uuid.UUID, today: date
) -> list[OverdueCandidate]:
    candidates: list[OverdueCandidate] = []

    actions = (
        await session.execute(
            select(
                Action.id,
                Action.action_code,
                Action.title,
                Action.due_date,
                Action.owner_membership_id,
                Action.priority,
            ).where(
                Action.tenant_id == tenant_id,
                Action.due_date < today,
                Action.status.notin_(CLOSED_ACTION_STATUSES),
            )
        )
    ).all()
    for action_id, code, title, due_date, owner_id, priority in actions:
        days = max((today - due_date).days, 0)
        try:
            severity = EscalationSeverity(priority)
        except ValueError:
            severity = deadline_severity(days)
        candidates.append(
            OverdueCandidate(
                source_type=EscalationSourceType.ACTION,
                source_id=action_id,
                source_reference=code,
                title=f"Corrective action: {title}",
                due_on=due_date,
                owner_membership_id=owner_id,
                severity=severity,
            )
        )

    dsrs = (
        await session.execute(
            select(
                DataSubjectRequest.id,
                DataSubjectRequest.request_code,
                DataSubjectRequest.due_at,
                DataSubjectRequest.created_by_membership_id,
            ).where(
                DataSubjectRequest.tenant_id == tenant_id,
                DataSubjectRequest.due_at < today,
                DataSubjectRequest.status.notin_(CLOSED_DSR_STATUSES),
            )
        )
    ).all()
    for dsr_id, code, due_date, owner_id in dsrs:
        days = max((today - due_date).days, 0)
        candidates.append(
            OverdueCandidate(
                source_type=EscalationSourceType.DSR,
                source_id=dsr_id,
                source_reference=code,
                title=f"Overdue data subject request {code}",
                due_on=due_date,
                owner_membership_id=owner_id,
                severity=_dsr_severity(days),
            )
        )

    dpias = (
        await session.execute(
            select(
                Dpia.id,
                Dpia.title,
                Dpia.next_review_at,
                Dpia.created_by_membership_id,
            ).where(
                Dpia.tenant_id == tenant_id,
                Dpia.next_review_at.is_not(None),
                Dpia.next_review_at < today,
                Dpia.status.notin_(CLOSED_DPIA_STATUSES),
            )
        )
    ).all()
    for dpia_id, dpia_title, dpia_due, dpia_owner_id in dpias:
        if dpia_due is None:
            continue
        days = max((today - dpia_due).days, 0)
        candidates.append(
            OverdueCandidate(
                source_type=EscalationSourceType.DPIA_REVIEW,
                source_id=dpia_id,
                source_reference=dpia_title[:120],
                title=f"Review DPIA: {dpia_title}",
                due_on=dpia_due,
                owner_membership_id=dpia_owner_id,
                severity=deadline_severity(days),
            )
        )

    activities = (
        await session.execute(
            select(
                ProcessingActivity.id,
                ProcessingActivity.activity_code,
                ProcessingActivity.name,
                ProcessingActivity.next_review_at,
                ProcessingActivity.owner_membership_id,
            ).where(
                ProcessingActivity.tenant_id == tenant_id,
                ProcessingActivity.next_review_at.is_not(None),
                ProcessingActivity.next_review_at < today,
                ProcessingActivity.status.in_(CLOSED_ACTIVITY_STATUSES),
            )
        )
    ).all()
    for activity_id, activity_code, activity_name, activity_due, activity_owner_id in activities:
        if activity_due is None:
            continue
        days = max((today - activity_due).days, 0)
        candidates.append(
            OverdueCandidate(
                source_type=EscalationSourceType.PROCESSING_ACTIVITY_REVIEW,
                source_id=activity_id,
                source_reference=activity_code,
                title=f"Review processing activity: {activity_name}",
                due_on=activity_due,
                owner_membership_id=activity_owner_id,
                severity=deadline_severity(days),
            )
        )

    vendors = (
        await session.execute(
            select(
                Vendor.id,
                Vendor.vendor_code,
                Vendor.name,
                Vendor.next_review_at,
                Vendor.owner_membership_id,
                Vendor.criticality,
            ).where(
                Vendor.tenant_id == tenant_id,
                Vendor.next_review_at.is_not(None),
                Vendor.next_review_at < today,
                Vendor.status != "terminated",
            )
        )
    ).all()
    for vendor_id, vendor_code, vendor_name, vendor_due, vendor_owner_id, criticality in vendors:
        if vendor_due is None:
            continue
        candidates.append(
            OverdueCandidate(
                source_type=EscalationSourceType.VENDOR_REVIEW,
                source_id=vendor_id,
                source_reference=vendor_code,
                title=f"Review vendor: {vendor_name}",
                due_on=vendor_due,
                owner_membership_id=vendor_owner_id,
                severity=_vendor_severity(criticality),
            )
        )

    return candidates


async def _escalation_reads(
    session: AsyncSession, escalations: list[RemediationEscalation], today: date
) -> list[EscalationRead]:
    if not escalations:
        return []
    owner_ids = {
        item.owner_membership_id for item in escalations if item.owner_membership_id is not None
    }
    owner_names: dict[uuid.UUID, str] = {}
    if owner_ids:
        rows = (
            await session.execute(
                select(OrganizationMembership.id, User.display_name)
                .join(User, User.id == OrganizationMembership.user_id)
                .where(
                    OrganizationMembership.tenant_id == escalations[0].tenant_id,
                    OrganizationMembership.id.in_(owner_ids),
                )
            )
        ).all()
        owner_names = {row[0]: row[1] for row in rows}
    return [
        EscalationRead(
            id=item.id,
            source_type=item.source_type,
            source_id=item.source_id,
            source_reference=item.source_reference,
            title=item.title,
            due_on=item.due_on,
            days_overdue=max((today - item.due_on).days, 0),
            owner_membership_id=item.owner_membership_id,
            owner_display_name=(
                owner_names.get(item.owner_membership_id)
                if item.owner_membership_id is not None
                else None
            ),
            severity=item.severity,
            status=item.status,
            notified_at=item.notified_at,
            resolved_at=item.resolved_at,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in escalations
    ]


async def list_escalations(
    session: AsyncSession,
    context: TenantContext,
    *,
    status: EscalationStatus | None = None,
    source_type: EscalationSourceType | None = None,
) -> EscalationListResponse:
    context.require(PermissionCode.REMEDIATION_READ)
    filters = [RemediationEscalation.tenant_id == context.organization_id]
    if status is not None:
        filters.append(RemediationEscalation.status == status.value)
    if source_type is not None:
        filters.append(RemediationEscalation.source_type == source_type.value)
    rows = list(
        await session.scalars(
            select(RemediationEscalation)
            .where(*filters)
            .order_by(
                RemediationEscalation.due_on.asc(),
                RemediationEscalation.created_at.asc(),
                RemediationEscalation.id.asc(),
            )
        )
    )
    today = datetime.now(UTC).date()
    return EscalationListResponse(
        items=await _escalation_reads(session, rows, today), total=len(rows)
    )


async def scan_and_escalate(
    session: AsyncSession,
    context: TenantContext,
    *,
    as_of: date | None = None,
) -> EscalationListResponse:
    context.require(PermissionCode.REMEDIATION_MANAGE)
    today = as_of or datetime.now(UTC).date()
    now = datetime.now(UTC)
    candidates = await _overdue_candidates(session, context.organization_id, today)
    existing_rows = list(
        await session.scalars(
            select(RemediationEscalation).where(
                RemediationEscalation.tenant_id == context.organization_id
            )
        )
    )
    existing = {(row.source_type, row.source_id, row.due_on): row for row in existing_rows}
    created_count = 0
    for candidate in candidates:
        key = (candidate.source_type.value, candidate.source_id, candidate.due_on)
        row = existing.get(key)
        if row is None:
            row = RemediationEscalation(
                tenant_id=context.organization_id,
                source_type=candidate.source_type.value,
                source_id=candidate.source_id,
                source_reference=candidate.source_reference,
                title=candidate.title[:300],
                due_on=candidate.due_on,
                owner_membership_id=candidate.owner_membership_id,
                severity=candidate.severity.value,
                status=EscalationStatus.OPEN.value,
            )
            session.add(row)
            created_count += 1
            try:
                await session.flush()
            except IntegrityError:
                await session.rollback()
                await restore_tenant_context(session, context)
                raise AppError(
                    409,
                    "conflict",
                    "Remediation scan conflicted with another scan; try again.",
                ) from None
            existing[key] = row
            await record_audit_event(
                session,
                context=context,
                action=cast(AuditAction, RemediationAuditAction.ESCALATED),
                entity_type="remediation_escalation",
                entity_id=row.id,
                metadata={
                    "source_type": candidate.source_type.value,
                    "source_reference": candidate.source_reference,
                    "due_on": candidate.due_on.isoformat(),
                    "severity": candidate.severity.value,
                },
            )
        if row.status == EscalationStatus.RESOLVED.value:
            continue
        if row.owner_membership_id is not None and row.notified_at is None:
            days_overdue = max((today - candidate.due_on).days, 0)
            await create_notification(
                session,
                tenant_id=context.organization_id,
                recipient_membership_id=row.owner_membership_id,
                title="Overdue remediation item",
                body=(
                    f"{candidate.title} ({candidate.source_reference}) was due on "
                    f"{candidate.due_on.isoformat()} and is {days_overdue} day(s) overdue."
                ),
                category="remediation",
                link_path=_link_path(candidate.source_type),
            )
            row.notified_at = now
            row.status = EscalationStatus.NOTIFIED.value
    await increment_metrics(session, {"remediation_escalations_total": created_count})
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        await restore_tenant_context(session, context)
        raise AppError(
            409,
            "conflict",
            "Remediation scan conflicted with another scan; try again.",
        ) from None
    await restore_tenant_context(session, context)
    rows = list(
        await session.scalars(
            select(RemediationEscalation)
            .where(RemediationEscalation.tenant_id == context.organization_id)
            .order_by(
                RemediationEscalation.due_on.asc(),
                RemediationEscalation.created_at.asc(),
                RemediationEscalation.id.asc(),
            )
        )
    )
    return EscalationListResponse(
        items=await _escalation_reads(session, rows, today), total=len(rows)
    )


async def update_escalation(
    session: AsyncSession,
    context: TenantContext,
    escalation_id: uuid.UUID,
    payload: EscalationUpdate,
) -> EscalationRead:
    context.require(PermissionCode.REMEDIATION_MANAGE)
    row = await session.scalar(
        select(RemediationEscalation).where(
            RemediationEscalation.id == escalation_id,
            RemediationEscalation.tenant_id == context.organization_id,
        )
    )
    if row is None:
        raise AppError(404, "not_found", "The requested remediation escalation was not found.")
    now = datetime.now(UTC)
    row.status = payload.status.value
    if payload.status is EscalationStatus.RESOLVED:
        row.resolved_at = now
    else:
        row.resolved_at = None
        if payload.status is EscalationStatus.NOTIFIED and row.notified_at is None:
            row.notified_at = now
    await session.flush()
    if payload.status is EscalationStatus.RESOLVED:
        await record_audit_event(
            session,
            context=context,
            action=cast(AuditAction, RemediationAuditAction.RESOLVED),
            entity_type="remediation_escalation",
            entity_id=row.id,
            metadata={
                "source_type": row.source_type,
                "source_reference": row.source_reference,
            },
        )
    await session.commit()
    await restore_tenant_context(session, context)
    stored = await session.scalar(
        select(RemediationEscalation).where(
            RemediationEscalation.id == escalation_id,
            RemediationEscalation.tenant_id == context.organization_id,
        )
    )
    if stored is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    return (await _escalation_reads(session, [stored], datetime.now(UTC).date()))[0]
