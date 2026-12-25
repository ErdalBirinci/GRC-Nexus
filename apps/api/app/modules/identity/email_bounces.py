"""Tenant-scoped invitation email bounce processing and failed address listing."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, case, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import (
    AuditAction,
    AuditEvent,
    record_audit_event,
    validate_audit_metadata,
)
from app.core.errors import AppError
from app.core.metrics import increment_metrics
from app.core.permissions import PermissionCode
from app.core.tenant_context import (
    TenantContext,
    set_current_tenant_setting,
    set_current_user_setting,
)
from app.modules.identity.models import (
    EmailBounceReport,
    FailedEmailAddress,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from app.modules.identity.schemas import (
    EmailBounceCreate,
    EmailBounceType,
    FailedEmailAddressRead,
)


def _failed_address_read(
    row: FailedEmailAddress, *, cleared_by_display_name: str | None = None
) -> FailedEmailAddressRead:
    return FailedEmailAddressRead(
        id=row.id,
        email=row.email,
        bounce_type=EmailBounceType(row.bounce_type),
        suppressed=row.suppressed,
        reason_code=row.reason_code,
        bounce_count=row.bounce_count,
        first_bounced_at=row.first_bounced_at,
        last_bounced_at=row.last_bounced_at,
        suppression_cleared_at=row.suppression_cleared_at,
        suppression_cleared_by_display_name=cleared_by_display_name,
    )


async def is_email_address_suppressed(session: AsyncSession, email: str) -> bool:
    suppressed = await session.scalar(
        select(FailedEmailAddress.id).where(
            FailedEmailAddress.email == email,
            FailedEmailAddress.suppressed.is_(True),
        )
    )
    return suppressed is not None


async def ensure_recipient_can_receive_invitation(session: AsyncSession, email: str) -> None:
    if await is_email_address_suppressed(session, email):
        raise AppError(
            409,
            "email_address_suppressed",
            "This email address previously hard-bounced and cannot receive invitations.",
        )


async def _cleared_by_display_name(session: AsyncSession, row: FailedEmailAddress) -> str | None:
    if row.suppression_cleared_by_membership_id is None:
        return None
    return await session.scalar(
        select(User.display_name)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(OrganizationMembership.id == row.suppression_cleared_by_membership_id)
    )


async def record_email_bounce(
    session: AsyncSession,
    payload: EmailBounceCreate,
    *,
    request_id: str | None,
) -> FailedEmailAddressRead:
    await set_current_tenant_setting(session, payload.organization_id)
    invitation = await session.scalar(
        select(OrganizationInvitation).where(OrganizationInvitation.id == payload.invitation_id)
    )
    if invitation is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    if invitation.email != payload.recipient:
        raise AppError(
            422,
            "validation_error",
            "The bounce recipient does not match the invitation.",
        )
    inviter_user_id = await session.scalar(
        select(OrganizationMembership.user_id).where(
            OrganizationMembership.id == invitation.invited_by_membership_id
        )
    )
    if inviter_user_id is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")

    now = datetime.now(UTC)
    if payload.event_id is not None:
        report_id = await session.scalar(
            pg_insert(EmailBounceReport)
            .values(
                id=uuid.uuid4(),
                tenant_id=payload.organization_id,
                external_event_id=payload.event_id,
                invitation_id=invitation.id,
                bounce_type=payload.bounce_type.value,
                received_at=now,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    EmailBounceReport.tenant_id,
                    EmailBounceReport.external_event_id,
                ]
            )
            .returning(EmailBounceReport.id)
        )
        if report_id is None:
            existing_report = await session.scalar(
                select(EmailBounceReport).where(
                    EmailBounceReport.tenant_id == payload.organization_id,
                    EmailBounceReport.external_event_id == payload.event_id,
                )
            )
            if existing_report is not None and (
                existing_report.invitation_id != invitation.id
                or existing_report.bounce_type != payload.bounce_type.value
            ):
                raise AppError(
                    409,
                    "conflict",
                    "This bounce event ID was already used for a different report.",
                )
            failed = await session.scalar(
                select(FailedEmailAddress).where(FailedEmailAddress.email == payload.recipient)
            )
            if failed is None:
                raise AppError(404, "not_found", "The requested resource was not found.")
            display_name = await _cleared_by_display_name(session, failed)
            read = _failed_address_read(failed, cleared_by_display_name=display_name)
            await session.rollback()
            return read

    is_hard = payload.bounce_type is EmailBounceType.HARD
    insert_statement = pg_insert(FailedEmailAddress).values(
        id=uuid.uuid4(),
        tenant_id=payload.organization_id,
        email=payload.recipient,
        bounce_type=payload.bounce_type.value,
        reason_code=payload.reason_code,
        bounce_count=1,
        suppressed=is_hard,
        first_bounced_at=now,
        last_bounced_at=now,
    )
    if is_hard:
        update_values: dict[str, object] = {
            "bounce_type": "hard",
            "reason_code": payload.reason_code,
            "suppressed": True,
            "bounce_count": FailedEmailAddress.bounce_count + 1,
            "last_bounced_at": now,
            "suppression_cleared_at": None,
            "suppression_cleared_by_membership_id": None,
        }
    else:
        update_values = {
            "reason_code": case(
                (FailedEmailAddress.suppressed.is_(False), payload.reason_code),
                else_=FailedEmailAddress.reason_code,
            ),
            "bounce_count": FailedEmailAddress.bounce_count + 1,
            "last_bounced_at": now,
        }
    failed = await session.scalar(
        insert_statement.on_conflict_do_update(
            index_elements=[FailedEmailAddress.tenant_id, FailedEmailAddress.email],
            set_=update_values,
        ).returning(FailedEmailAddress)
    )
    if failed is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")

    await set_current_user_setting(session, inviter_user_id)
    session.add(
        AuditEvent(
            tenant_id=payload.organization_id,
            actor_user_id=inviter_user_id,
            actor_membership_id=invitation.invited_by_membership_id,
            action=AuditAction.INVITATION_EMAIL_BOUNCED.value,
            entity_type="organization_invitation",
            entity_id=invitation.id,
            occurred_at=now,
            request_id=request_id,
            safe_metadata=validate_audit_metadata(
                {
                    "role_id": str(invitation.role_id),
                    "bounce_type": failed.bounce_type,
                    "reason_code": failed.reason_code or "unspecified",
                    "bounce_count": failed.bounce_count,
                    "suppressed": failed.suppressed,
                }
            ),
        )
    )
    await session.flush()
    await increment_metrics(session, {"bounced_total": 1})
    await session.commit()
    return _failed_address_read(failed)


async def list_failed_email_addresses(
    session: AsyncSession, context: TenantContext
) -> list[FailedEmailAddressRead]:
    context.require(PermissionCode.USER_READ)
    rows = (
        await session.execute(
            select(FailedEmailAddress, User.display_name)
            .outerjoin(
                OrganizationMembership,
                and_(
                    OrganizationMembership.tenant_id == FailedEmailAddress.tenant_id,
                    OrganizationMembership.id
                    == FailedEmailAddress.suppression_cleared_by_membership_id,
                ),
            )
            .outerjoin(User, User.id == OrganizationMembership.user_id)
            .order_by(
                FailedEmailAddress.last_bounced_at.desc(),
                FailedEmailAddress.email.asc(),
            )
        )
    ).all()
    return [
        _failed_address_read(row, cleared_by_display_name=display_name)
        for row, display_name in rows
    ]


async def clear_email_suppression(
    session: AsyncSession, context: TenantContext, failed_address_id: uuid.UUID
) -> FailedEmailAddressRead:
    context.require(PermissionCode.USER_MANAGE)
    row = await session.scalar(
        select(FailedEmailAddress)
        .where(FailedEmailAddress.id == failed_address_id)
        .with_for_update()
    )
    if row is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    if not row.suppressed:
        raise AppError(409, "conflict", "This email address is not suppressed.")
    now = datetime.now(UTC)
    row.suppressed = False
    row.suppression_cleared_at = now
    row.suppression_cleared_by_membership_id = context.membership_id
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.INVITATION_EMAIL_SUPPRESSION_CLEARED,
        entity_type="failed_email_address",
        entity_id=row.id,
        metadata={
            "bounce_type": row.bounce_type,
            "reason_code": row.reason_code or "unspecified",
            "bounce_count": row.bounce_count,
        },
    )
    await session.commit()
    return _failed_address_read(row, cleared_by_display_name=context.user.display_name)
