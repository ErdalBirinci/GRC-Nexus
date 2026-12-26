"""Tenant-scoped notifications and approval request services."""

import uuid
from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditEvent, validate_audit_metadata
from app.core.errors import AppError
from app.core.members import require_active_membership
from app.core.permissions import PermissionCode
from app.core.tenant_context import TenantContext, restore_tenant_context
from app.modules.documents.models import Document
from app.modules.evidence.models import EvidenceItem
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    RolePermission,
    User,
)
from app.modules.notifications.models import ApprovalRequest, Notification
from app.modules.notifications.schemas import (
    ApprovalCreate,
    ApprovalDecision,
    ApprovalDecisionChoice,
    ApprovalRead,
    ApprovalResourceType,
    ApprovalStatus,
    MembershipRef,
    NotificationRead,
)

_RESOURCE_EXISTS_SQL: dict[ApprovalResourceType, str] = {
    ApprovalResourceType.RISK_ACCEPTANCE: (
        "SELECT 1 FROM risk_acceptances WHERE tenant_id = :tenant_id AND id = :resource_id LIMIT 1"
    ),
    ApprovalResourceType.VENDOR: (
        "SELECT 1 FROM vendors WHERE tenant_id = :tenant_id AND id = :resource_id LIMIT 1"
    ),
    ApprovalResourceType.ASSET: (
        "SELECT 1 FROM assets WHERE tenant_id = :tenant_id AND id = :resource_id LIMIT 1"
    ),
}
_APPROVER_LINK_PATH = "/approvals"


async def create_notification(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    recipient_membership_id: uuid.UUID,
    title: str,
    body: str,
    category: str | None = None,
    link_path: str | None = None,
) -> Notification:
    """Add a notification to the current transaction without committing."""

    clean_title = title.strip()
    clean_body = body.strip()
    if not clean_title or len(clean_title) > 200:
        raise ValueError("Notification title must be 1-200 characters.")
    if not clean_body:
        raise ValueError("Notification body must not be blank.")
    clean_category = category.strip() if category is not None else None
    clean_link = link_path.strip() if link_path is not None else None
    notification = Notification(
        tenant_id=tenant_id,
        recipient_membership_id=recipient_membership_id,
        title=clean_title,
        body=clean_body,
        category=clean_category or None,
        link_path=clean_link or None,
    )
    session.add(notification)
    await session.flush()
    return notification


def _notification_read(notification: Notification) -> NotificationRead:
    return NotificationRead.model_validate(notification, from_attributes=True)


async def list_notifications(
    session: AsyncSession,
    context: TenantContext,
    *,
    unread_only: bool,
    limit: int,
) -> tuple[list[NotificationRead], int]:
    recipient_filter = (
        Notification.tenant_id == context.organization_id,
        Notification.recipient_membership_id == context.membership_id,
    )
    statement = select(Notification).where(*recipient_filter)
    if unread_only:
        statement = statement.where(Notification.read_at.is_(None))
    statement = statement.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(
        limit
    )
    rows = list(await session.scalars(statement))
    unread_count = len(
        list(
            await session.scalars(
                select(Notification.id).where(
                    *recipient_filter,
                    Notification.read_at.is_(None),
                )
            )
        )
    )
    return [_notification_read(row) for row in rows], unread_count


async def mark_notification_read(
    session: AsyncSession,
    context: TenantContext,
    notification_id: uuid.UUID,
) -> NotificationRead:
    notification = await session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.tenant_id == context.organization_id,
            Notification.recipient_membership_id == context.membership_id,
        )
    )
    if notification is None:
        raise AppError(404, "not_found", "The requested notification was not found.")
    if notification.read_at is None:
        notification.read_at = datetime.now(UTC)
        await session.flush()
    read = _notification_read(notification)
    await session.commit()
    return read


async def mark_all_notifications_read(session: AsyncSession, context: TenantContext) -> int:
    result = await session.execute(
        update(Notification)
        .where(
            Notification.tenant_id == context.organization_id,
            Notification.recipient_membership_id == context.membership_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=datetime.now(UTC))
    )
    await session.commit()
    return int(getattr(result, "rowcount", 0) or 0)


async def _membership_refs(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    membership_ids: set[uuid.UUID],
) -> dict[uuid.UUID, MembershipRef]:
    if not membership_ids:
        return {}
    rows = (
        await session.execute(
            select(OrganizationMembership.id, User.display_name, User.email)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.tenant_id == tenant_id,
                OrganizationMembership.id.in_(membership_ids),
            )
        )
    ).all()
    return {row[0]: MembershipRef(id=row[0], display_name=row[1], email=row[2]) for row in rows}


async def _approver_membership_ids(session: AsyncSession, tenant_id: uuid.UUID) -> set[uuid.UUID]:
    rows = await session.scalars(
        select(OrganizationMembership.id)
        .join(
            MembershipRole,
            (MembershipRole.membership_id == OrganizationMembership.id)
            & (MembershipRole.tenant_id == OrganizationMembership.tenant_id),
        )
        .join(
            RolePermission,
            (RolePermission.role_id == MembershipRole.role_id)
            & (RolePermission.tenant_id == MembershipRole.tenant_id),
        )
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            OrganizationMembership.tenant_id == tenant_id,
            OrganizationMembership.status == "active",
            Permission.code == PermissionCode.APPROVAL_DECIDE.value,
        )
        .distinct()
    )
    return set(rows)


async def _ensure_resource_exists(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    resource_type: ApprovalResourceType,
    resource_id: uuid.UUID,
) -> None:
    if resource_type is ApprovalResourceType.DOCUMENT:
        found = await session.scalar(
            select(Document.id).where(Document.id == resource_id, Document.tenant_id == tenant_id)
        )
    elif resource_type is ApprovalResourceType.EVIDENCE:
        found = await session.scalar(
            select(EvidenceItem.id).where(
                EvidenceItem.id == resource_id, EvidenceItem.tenant_id == tenant_id
            )
        )
    else:
        found = await session.scalar(
            text(_RESOURCE_EXISTS_SQL[resource_type]),
            {"tenant_id": tenant_id, "resource_id": resource_id},
        )
    if found is None:
        raise AppError(
            422,
            "validation_error",
            "The selected resource is not available in this organization.",
        )


async def _record_audit_event(
    session: AsyncSession,
    context: TenantContext,
    *,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    metadata: Mapping[str, object] | None = None,
) -> AuditEvent:
    """Append a tenant audit event for an approval workflow action."""

    event = AuditEvent(
        tenant_id=context.organization_id,
        actor_user_id=context.user.id,
        actor_membership_id=context.membership_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        request_id=context.request_id,
        safe_metadata=validate_audit_metadata(metadata),
    )
    session.add(event)
    await session.flush()
    return event


def _approval_read(approval: ApprovalRequest, refs: dict[uuid.UUID, MembershipRef]) -> ApprovalRead:
    requester = refs.get(approval.requested_by_membership_id)
    if requester is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    decider = (
        refs.get(approval.decided_by_membership_id)
        if approval.decided_by_membership_id is not None
        else None
    )
    return ApprovalRead(
        id=approval.id,
        resource_type=ApprovalResourceType(approval.resource_type),
        resource_id=approval.resource_id,
        title=approval.title,
        reason=approval.reason,
        status=ApprovalStatus(approval.status),
        requested_by=requester,
        decided_by=decider,
        decision_note=approval.decision_note,
        created_at=approval.created_at,
        decided_at=approval.decided_at,
    )


async def create_approval_request(
    session: AsyncSession,
    context: TenantContext,
    payload: ApprovalCreate,
) -> ApprovalRead:
    """Create a pending approval request and notify eligible approvers."""

    await require_active_membership(
        session,
        context.membership_id,
        tenant_id=context.organization_id,
        message="The requester must be an active member of this organization.",
    )
    await _ensure_resource_exists(
        session, context.organization_id, payload.resource_type, payload.resource_id
    )
    approval = ApprovalRequest(
        tenant_id=context.organization_id,
        resource_type=payload.resource_type.value,
        resource_id=payload.resource_id,
        title=payload.title,
        reason=payload.reason,
        requested_by_membership_id=context.membership_id,
        status=ApprovalStatus.PENDING.value,
    )
    session.add(approval)
    await session.flush()
    await session.refresh(approval)
    approver_ids = await _approver_membership_ids(session, context.organization_id)
    for approver_id in sorted(approver_ids):
        await create_notification(
            session,
            tenant_id=context.organization_id,
            recipient_membership_id=approver_id,
            title=f"Approval requested: {approval.title}"[:200],
            body=(
                f"{context.user.display_name} requested approval for "
                f"{approval.resource_type.replace('_', ' ')}: {approval.title}"
            ),
            category="approval",
            link_path=_APPROVER_LINK_PATH,
        )
    await _record_audit_event(
        session,
        context,
        action="approval.requested",
        entity_type="approval_request",
        entity_id=approval.id,
        metadata={
            "resource_type": approval.resource_type,
            "resource_id": str(approval.resource_id),
            "status": approval.status,
        },
    )
    await session.commit()
    await restore_tenant_context(session, context)
    refs = await _membership_refs(session, context.organization_id, {context.membership_id})
    return _approval_read(approval, refs)


async def list_approval_requests(
    session: AsyncSession,
    context: TenantContext,
    *,
    status: ApprovalStatus | None = None,
) -> list[ApprovalRead]:
    context.require(PermissionCode.APPROVAL_DECIDE)
    statement = select(ApprovalRequest).where(ApprovalRequest.tenant_id == context.organization_id)
    if status is not None:
        statement = statement.where(ApprovalRequest.status == status.value)
    statement = statement.order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id.desc())
    approvals = list(await session.scalars(statement))
    membership_ids = {approval.requested_by_membership_id for approval in approvals}
    membership_ids.update(
        approval.decided_by_membership_id
        for approval in approvals
        if approval.decided_by_membership_id is not None
    )
    refs = await _membership_refs(session, context.organization_id, membership_ids)
    return [_approval_read(approval, refs) for approval in approvals]


async def decide_approval_request(
    session: AsyncSession,
    context: TenantContext,
    approval_id: uuid.UUID,
    payload: ApprovalDecision,
) -> ApprovalRead:
    context.require(PermissionCode.APPROVAL_DECIDE)
    approval = await session.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.tenant_id == context.organization_id,
        )
        .with_for_update()
    )
    if approval is None:
        raise AppError(404, "not_found", "The requested approval was not found.")
    if approval.status != ApprovalStatus.PENDING.value:
        raise AppError(409, "conflict", "This approval request has already been decided.")
    if approval.requested_by_membership_id == context.membership_id:
        raise AppError(
            403,
            "self_approval_forbidden",
            "You cannot decide your own approval request.",
        )
    if payload.decision is ApprovalDecisionChoice.APPROVED:
        status = ApprovalStatus.APPROVED.value
    else:
        status = ApprovalStatus.REJECTED.value
    approval.status = status
    approval.decided_by_membership_id = context.membership_id
    approval.decision_note = payload.note
    approval.decided_at = datetime.now(UTC)
    await session.flush()
    await create_notification(
        session,
        tenant_id=context.organization_id,
        recipient_membership_id=approval.requested_by_membership_id,
        title=f"Approval {status}: {approval.title}"[:200],
        body=(
            f"{context.user.display_name} {status} your approval request "
            f"'{approval.title}'. Note: {payload.note}"
        ),
        category="approval",
        link_path=_APPROVER_LINK_PATH,
    )
    await _record_audit_event(
        session,
        context,
        action="approval.decided",
        entity_type="approval_request",
        entity_id=approval.id,
        metadata={
            "resource_type": approval.resource_type,
            "resource_id": str(approval.resource_id),
            "status": approval.status,
        },
    )
    await session.commit()
    await restore_tenant_context(session, context)
    refs = await _membership_refs(
        session,
        context.organization_id,
        {approval.requested_by_membership_id, context.membership_id},
    )
    return _approval_read(approval, refs)
