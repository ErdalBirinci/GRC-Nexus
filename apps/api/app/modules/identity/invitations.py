"""Tenant-scoped invitation lifecycle and invitation-bound OIDC onboarding."""

import hashlib
import math
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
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
from app.modules.identity.email_bounces import ensure_recipient_can_receive_invitation
from app.modules.identity.models import (
    InvitationEmailOutbox,
    InvitationEmailRateLimit,
    InvitationEmailReminder,
    MembershipRole,
    OrganizationInvitation,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.identity.schemas import (
    InvitationEmailDeliveryRead,
    InvitationEmailDeliveryStatus,
    InvitationRead,
    InvitationStatus,
    RoleRef,
    normalize_invitation_email,
)

INVITATION_LOOKUP_SETTING = "app.invitation_token_hash"
RATE_LIMIT_KEY_PREFIX = "invitation-email-rate-limit:"


def generate_invitation_token() -> str:
    return secrets.token_urlsafe(32)


def hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_invitation_rate_limit_recipient(email: str) -> str:
    return hashlib.sha256(f"{RATE_LIMIT_KEY_PREFIX}{email}".encode()).hexdigest()


class InvitationAcceptanceError(Exception):
    """Invitation acceptance rejected during OIDC login."""

    def __init__(self, reason: str, *, actor_user_id: uuid.UUID | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.actor_user_id = actor_user_id


@dataclass(frozen=True)
class AcceptedInvitation:
    user: User
    invitation: OrganizationInvitation
    membership_id: uuid.UUID


def _invitation_metadata(invitation: OrganizationInvitation) -> dict[str, object]:
    return {"email": invitation.email, "role_id": str(invitation.role_id)}


def _reset_invitation_token(
    invitation: OrganizationInvitation, *, now: datetime, ttl_seconds: int
) -> None:
    # The worker rotates the hash again when it generates the emailed token.
    invitation.status = "pending"
    invitation.token_hash = hash_invitation_token(generate_invitation_token())
    invitation.expires_at = now + timedelta(seconds=ttl_seconds)
    invitation.accepted_at = None
    invitation.revoked_at = None


def _email_delivery_read(
    outbox: InvitationEmailOutbox | None,
) -> InvitationEmailDeliveryRead:
    if outbox is None:
        return InvitationEmailDeliveryRead(
            status=InvitationEmailDeliveryStatus.NOT_QUEUED,
            attempts=0,
            last_error_code=None,
            next_attempt_at=None,
            sent_at=None,
        )
    if outbox.status == "pending":
        status = (
            InvitationEmailDeliveryStatus.RETRYING
            if outbox.attempts > 0
            else InvitationEmailDeliveryStatus.QUEUED
        )
    else:
        status = {
            "processing": InvitationEmailDeliveryStatus.SENDING,
            "sent": InvitationEmailDeliveryStatus.DELIVERED,
            "failed": InvitationEmailDeliveryStatus.FAILED,
            "cancelled": InvitationEmailDeliveryStatus.CANCELLED,
        }[outbox.status]
    return InvitationEmailDeliveryRead(
        status=status,
        attempts=outbox.attempts,
        last_error_code=(
            outbox.last_error_code
            if status
            in {
                InvitationEmailDeliveryStatus.RETRYING,
                InvitationEmailDeliveryStatus.FAILED,
                InvitationEmailDeliveryStatus.CANCELLED,
            }
            else None
        ),
        next_attempt_at=(
            outbox.next_attempt_at
            if status
            in {
                InvitationEmailDeliveryStatus.QUEUED,
                InvitationEmailDeliveryStatus.RETRYING,
            }
            else None
        ),
        sent_at=(outbox.sent_at if status is InvitationEmailDeliveryStatus.DELIVERED else None),
    )


async def _get_invitation_outbox(
    session: AsyncSession, invitation_id: uuid.UUID
) -> InvitationEmailOutbox | None:
    return await session.scalar(
        select(InvitationEmailOutbox).where(InvitationEmailOutbox.invitation_id == invitation_id)
    )


def _invitation_read(
    invitation: OrganizationInvitation,
    role: Role,
    outbox: InvitationEmailOutbox | None,
) -> InvitationRead:
    return InvitationRead(
        id=invitation.id,
        email=invitation.email,
        role=RoleRef(id=role.id, name=role.name),
        status=InvitationStatus(invitation.status),
        email_delivery=_email_delivery_read(outbox),
        invited_by_membership_id=invitation.invited_by_membership_id,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        revoked_at=invitation.revoked_at,
        created_at=invitation.created_at,
        updated_at=invitation.updated_at,
    )


async def _get_invitation_role(session: AsyncSession, role_id: uuid.UUID) -> Role:
    role = await session.scalar(select(Role).where(Role.id == role_id))
    if role is None:
        raise AppError(422, "validation_error", "One or more roles are not available.")
    return role


async def _role_permission_codes(session: AsyncSession, role_id: uuid.UUID) -> set[str]:
    rows = await session.scalars(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
    )
    return set(rows)


def _ensure_role_assignable(context: TenantContext, codes: set[str]) -> None:
    if any(code not in context.permissions for code in codes):
        raise AppError(
            403,
            "permission_denied",
            "You cannot invite users to roles with permissions you do not possess.",
        )


async def _ensure_not_member(session: AsyncSession, tenant_id: uuid.UUID, email: str) -> None:
    user_id = await session.scalar(select(User.id).where(func.lower(User.email) == email))
    if user_id is None:
        return
    membership = await session.scalar(
        select(OrganizationMembership.id).where(
            OrganizationMembership.tenant_id == tenant_id,
            OrganizationMembership.user_id == user_id,
        )
    )
    if membership is not None:
        raise AppError(409, "conflict", "This user is already an organization member.")


async def _record_invitation_event(
    session: AsyncSession,
    invitation: OrganizationInvitation,
    *,
    action: AuditAction,
    actor_user_id: uuid.UUID,
    actor_membership_id: uuid.UUID,
    request_id: str | None,
    metadata: dict[str, object],
) -> None:
    await set_current_tenant_setting(session, invitation.tenant_id)
    await set_current_user_setting(session, actor_user_id)
    session.add(
        AuditEvent(
            tenant_id=invitation.tenant_id,
            actor_user_id=actor_user_id,
            actor_membership_id=actor_membership_id,
            action=action.value,
            entity_type="organization_invitation",
            entity_id=invitation.id,
            request_id=request_id,
            safe_metadata=validate_audit_metadata(metadata),
        )
    )
    await session.flush()


async def _cancel_invitation_emails(
    session: AsyncSession, invitation_id: uuid.UUID, *, code: str
) -> InvitationEmailOutbox | None:
    job = await session.scalar(
        select(InvitationEmailOutbox)
        .where(InvitationEmailOutbox.invitation_id == invitation_id)
        .with_for_update()
    )
    reminder = await session.scalar(
        select(InvitationEmailReminder)
        .where(InvitationEmailReminder.invitation_id == invitation_id)
        .with_for_update()
    )
    if reminder is not None and reminder.status in {"pending", "processing"}:
        reminder.status = "cancelled"
        reminder.locked_at = None
        reminder.last_error_code = code
    if job is None or job.status not in {"pending", "processing"}:
        return None
    job.status = "cancelled"
    job.locked_at = None
    job.last_error_code = code
    return job


async def _lock_invitation_outbox(
    session: AsyncSession, invitation_id: uuid.UUID
) -> InvitationEmailOutbox | None:
    return await session.scalar(
        select(InvitationEmailOutbox)
        .where(InvitationEmailOutbox.invitation_id == invitation_id)
        .with_for_update()
    )


def _ensure_resend_cooldown(
    job: InvitationEmailOutbox | None, *, now: datetime, cooldown_seconds: int
) -> None:
    if job is None:
        return
    remaining_seconds = cooldown_seconds - (now - job.requested_at).total_seconds()
    if remaining_seconds <= 0:
        return
    retry_after = max(1, math.ceil(remaining_seconds))
    raise AppError(
        429,
        "invitation_resend_cooldown",
        f"This invitation email was queued recently. Try again in {retry_after} seconds.",
        headers={"Retry-After": str(retry_after)},
    )


async def _reserve_invitation_email_quota(
    session: AsyncSession,
    email: str,
    *,
    now: datetime,
    max_sends: int,
    window_seconds: int,
) -> None:
    recipient_hash = hash_invitation_rate_limit_recipient(email)
    await session.execute(
        pg_insert(InvitationEmailRateLimit)
        .values(
            recipient_hash=recipient_hash,
            window_started_at=now,
            send_count=0,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["recipient_hash"])
    )
    rate = await session.scalar(
        select(InvitationEmailRateLimit)
        .where(InvitationEmailRateLimit.recipient_hash == recipient_hash)
        .with_for_update()
    )
    if rate is None:
        raise AppError(503, "service_unavailable", "The service is temporarily unavailable.")
    window_end = rate.window_started_at + timedelta(seconds=window_seconds)
    if now >= window_end:
        rate.window_started_at = now
        rate.send_count = 0
        window_end = now + timedelta(seconds=window_seconds)
    if rate.send_count >= max_sends:
        retry_after = max(1, math.ceil((window_end - now).total_seconds()))
        raise AppError(
            429,
            "invitation_rate_limited",
            "Too many invitation emails were sent to this address. "
            f"Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )
    rate.send_count += 1
    rate.updated_at = now


async def _enqueue_resend(
    session: AsyncSession,
    invitation: OrganizationInvitation,
    *,
    now: datetime,
    job: InvitationEmailOutbox | None,
) -> None:
    if job is None:
        session.add(
            InvitationEmailOutbox(
                tenant_id=invitation.tenant_id,
                invitation_id=invitation.id,
                generation=2,
                status="pending",
                attempts=0,
                next_attempt_at=now,
                requested_at=now,
            )
        )
        return
    job.generation += 1
    job.status = "pending"
    job.attempts = 0
    job.next_attempt_at = now
    job.locked_at = None
    job.sent_at = None
    job.last_error_code = None
    job.requested_at = now


async def _expire_invitation(
    session: AsyncSession,
    invitation: OrganizationInvitation,
    *,
    request_id: str | None,
) -> None:
    await set_current_tenant_setting(session, invitation.tenant_id)
    inviter_user_id = await session.scalar(
        select(OrganizationMembership.user_id).where(
            OrganizationMembership.id == invitation.invited_by_membership_id
        )
    )
    invitation.status = "expired"
    await session.flush()
    cancelled_job = await _cancel_invitation_emails(
        session, invitation.id, code="invitation_expired"
    )
    if inviter_user_id is not None:
        await _record_invitation_event(
            session,
            invitation,
            action=AuditAction.INVITATION_EXPIRED,
            actor_user_id=inviter_user_id,
            actor_membership_id=invitation.invited_by_membership_id,
            request_id=request_id,
            metadata=_invitation_metadata(invitation),
        )
    if cancelled_job is not None:
        await increment_metrics(session, {"cancelled_total": 1})
        if inviter_user_id is not None:
            await _record_invitation_event(
                session,
                invitation,
                action=AuditAction.INVITATION_EMAIL_CANCELLED,
                actor_user_id=inviter_user_id,
                actor_membership_id=invitation.invited_by_membership_id,
                request_id=request_id,
                metadata={
                    "role_id": str(invitation.role_id),
                    "reason": "invitation_expired",
                    "generation": cancelled_job.generation,
                },
            )


async def _expire_pending_invitations(
    session: AsyncSession,
    context: TenantContext,
    *,
    now: datetime,
) -> bool:
    expired = (
        await session.scalars(
            select(OrganizationInvitation)
            .where(
                OrganizationInvitation.status == "pending",
                OrganizationInvitation.expires_at <= now,
            )
            .with_for_update()
        )
    ).all()
    if not expired:
        return False
    for invitation in expired:
        await _expire_invitation(session, invitation, request_id=context.request_id)
    await set_current_tenant_setting(session, context.organization_id)
    await set_current_user_setting(session, context.user.id)
    return True


async def list_invitations(session: AsyncSession, context: TenantContext) -> list[InvitationRead]:
    context.require(PermissionCode.USER_READ)
    now = datetime.now(UTC)
    if await _expire_pending_invitations(session, context, now=now):
        await session.commit()
        await set_current_tenant_setting(session, context.organization_id)
        await set_current_user_setting(session, context.user.id)
    rows = (
        await session.execute(
            select(OrganizationInvitation, Role, InvitationEmailOutbox)
            .join(Role, Role.id == OrganizationInvitation.role_id)
            .outerjoin(
                InvitationEmailOutbox,
                InvitationEmailOutbox.invitation_id == OrganizationInvitation.id,
            )
            .order_by(OrganizationInvitation.created_at.desc(), OrganizationInvitation.id.desc())
        )
    ).all()
    return [_invitation_read(invitation, role, outbox) for invitation, role, outbox in rows]


async def create_invitation(
    session: AsyncSession,
    context: TenantContext,
    *,
    email: str,
    role_id: uuid.UUID,
    ttl_seconds: int,
    email_rate_limit_max_sends: int,
    email_rate_limit_window_seconds: int,
) -> InvitationRead:
    context.require(PermissionCode.USER_MANAGE)
    normalized_email = normalize_invitation_email(email)
    await ensure_recipient_can_receive_invitation(session, normalized_email)
    await _expire_pending_invitations(session, context, now=datetime.now(UTC))

    role = await _get_invitation_role(session, role_id)
    _ensure_role_assignable(context, await _role_permission_codes(session, role.id))
    await _ensure_not_member(session, context.organization_id, normalized_email)
    pending = await session.scalar(
        select(OrganizationInvitation.id).where(
            OrganizationInvitation.email == normalized_email,
            OrganizationInvitation.status == "pending",
        )
    )
    if pending is not None:
        raise AppError(409, "conflict", "A pending invitation already exists for this email.")

    now = datetime.now(UTC)
    await _reserve_invitation_email_quota(
        session,
        normalized_email,
        now=now,
        max_sends=email_rate_limit_max_sends,
        window_seconds=email_rate_limit_window_seconds,
    )
    invitation = OrganizationInvitation(
        tenant_id=context.organization_id,
        email=normalized_email,
        role_id=role.id,
        invited_by_membership_id=context.membership_id,
    )
    _reset_invitation_token(invitation, now=now, ttl_seconds=ttl_seconds)
    session.add(invitation)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A pending invitation already exists for this email."
        ) from None
    session.add(
        InvitationEmailOutbox(
            tenant_id=invitation.tenant_id,
            invitation_id=invitation.id,
            generation=1,
            status="pending",
            attempts=0,
            next_attempt_at=now,
            requested_at=now,
        )
    )
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.INVITATION_CREATED,
        entity_type="organization_invitation",
        entity_id=invitation.id,
        metadata=_invitation_metadata(invitation),
    )
    await increment_metrics(session, {"send_total": 1})
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A pending invitation already exists for this email."
        ) from None
    await set_current_tenant_setting(session, context.organization_id)
    await set_current_user_setting(session, context.user.id)
    await session.refresh(invitation)
    outbox = await _get_invitation_outbox(session, invitation.id)
    return _invitation_read(invitation, role, outbox)


async def resend_invitation(
    session: AsyncSession,
    context: TenantContext,
    invitation_id: uuid.UUID,
    *,
    ttl_seconds: int,
    resend_cooldown_seconds: int,
    email_rate_limit_max_sends: int,
    email_rate_limit_window_seconds: int,
) -> InvitationRead:
    context.require(PermissionCode.USER_MANAGE)
    invitation = await session.scalar(
        select(OrganizationInvitation)
        .where(OrganizationInvitation.id == invitation_id)
        .with_for_update()
    )
    if invitation is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    if invitation.status in {"accepted", "revoked"}:
        raise AppError(409, "conflict", "Only pending or expired invitations can be resent.")
    await ensure_recipient_can_receive_invitation(session, invitation.email)

    now = datetime.now(UTC)
    if invitation.status == "pending" and invitation.expires_at <= now:
        await _expire_invitation(session, invitation, request_id=context.request_id)
        await set_current_tenant_setting(session, context.organization_id)
        await set_current_user_setting(session, context.user.id)

    role = await _get_invitation_role(session, invitation.role_id)
    _ensure_role_assignable(context, await _role_permission_codes(session, role.id))
    await _ensure_not_member(session, context.organization_id, invitation.email)
    duplicate = await session.scalar(
        select(OrganizationInvitation.id).where(
            OrganizationInvitation.email == invitation.email,
            OrganizationInvitation.status == "pending",
            OrganizationInvitation.id != invitation.id,
        )
    )
    if duplicate is not None:
        raise AppError(409, "conflict", "A pending invitation already exists for this email.")

    outbox_job = await _lock_invitation_outbox(session, invitation.id)
    _ensure_resend_cooldown(outbox_job, now=now, cooldown_seconds=resend_cooldown_seconds)
    await _reserve_invitation_email_quota(
        session,
        invitation.email,
        now=now,
        max_sends=email_rate_limit_max_sends,
        window_seconds=email_rate_limit_window_seconds,
    )
    _reset_invitation_token(invitation, now=now, ttl_seconds=ttl_seconds)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A pending invitation already exists for this email."
        ) from None
    await _enqueue_resend(session, invitation, now=now, job=outbox_job)
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.INVITATION_RESENT,
        entity_type="organization_invitation",
        entity_id=invitation.id,
        metadata=_invitation_metadata(invitation),
    )
    await increment_metrics(session, {"resend_total": 1})
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A pending invitation already exists for this email."
        ) from None
    await set_current_tenant_setting(session, context.organization_id)
    await set_current_user_setting(session, context.user.id)
    await session.refresh(invitation)
    outbox = await _get_invitation_outbox(session, invitation.id)
    return _invitation_read(invitation, role, outbox)


async def revoke_invitation(
    session: AsyncSession,
    context: TenantContext,
    invitation_id: uuid.UUID,
) -> InvitationRead:
    context.require(PermissionCode.USER_MANAGE)
    invitation = await session.scalar(
        select(OrganizationInvitation)
        .where(OrganizationInvitation.id == invitation_id)
        .with_for_update()
    )
    if invitation is None:
        raise AppError(404, "not_found", "The requested resource was not found.")
    role = await _get_invitation_role(session, invitation.role_id)
    if invitation.status != "pending":
        raise AppError(409, "conflict", "Only pending invitations can be revoked.")

    now = datetime.now(UTC)
    if invitation.expires_at <= now:
        await _expire_invitation(session, invitation, request_id=context.request_id)
        await session.commit()
        raise AppError(409, "conflict", "This invitation has expired.")

    invitation.status = "revoked"
    invitation.revoked_at = now
    await session.flush()
    cancelled_job = await _cancel_invitation_emails(
        session, invitation.id, code="invitation_revoked"
    )
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.INVITATION_REVOKED,
        entity_type="organization_invitation",
        entity_id=invitation.id,
        metadata=_invitation_metadata(invitation),
    )
    if cancelled_job is not None:
        await record_audit_event(
            session,
            context=context,
            action=AuditAction.INVITATION_EMAIL_CANCELLED,
            entity_type="organization_invitation",
            entity_id=invitation.id,
            metadata={
                "role_id": str(invitation.role_id),
                "reason": "invitation_revoked",
                "generation": cancelled_job.generation,
            },
        )
        await increment_metrics(session, {"cancelled_total": 1})
    await session.commit()
    await set_current_tenant_setting(session, context.organization_id)
    await set_current_user_setting(session, context.user.id)
    await session.refresh(invitation)
    outbox = await _get_invitation_outbox(session, invitation.id)
    return _invitation_read(invitation, role, outbox)


async def _lock_invitation_by_token_hash(
    session: AsyncSession, token_hash: str
) -> OrganizationInvitation | None:
    await session.execute(select(func.set_config(INVITATION_LOOKUP_SETTING, token_hash, True)))
    try:
        candidate = await session.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.token_hash == token_hash)
        )
    finally:
        await session.execute(select(func.set_config(INVITATION_LOOKUP_SETTING, "", True)))
    if candidate is None:
        return None
    await set_current_tenant_setting(session, candidate.tenant_id)
    return await session.scalar(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.id == candidate.id,
            OrganizationInvitation.token_hash == token_hash,
        )
        .with_for_update()
    )


async def validate_invitation_token_for_login(
    session: AsyncSession,
    token_hash: str,
    *,
    now: datetime,
    request_id: str,
) -> None:
    invitation = await _lock_invitation_by_token_hash(session, token_hash)
    if invitation is None or invitation.status != "pending":
        raise InvitationAcceptanceError("invitation_invalid")
    if invitation.expires_at <= now:
        await _expire_invitation(session, invitation, request_id=request_id)
        raise InvitationAcceptanceError("invitation_expired")


async def accept_invitation_for_login(
    session: AsyncSession,
    *,
    token_hash: str,
    subject: str,
    email: str | None,
    email_verified: bool,
    display_name: str | None,
    request_id: str,
    now: datetime,
) -> AcceptedInvitation:
    invitation = await _lock_invitation_by_token_hash(session, token_hash)
    if invitation is None or invitation.status != "pending":
        raise InvitationAcceptanceError("invitation_invalid")
    if invitation.expires_at <= now:
        await _expire_invitation(session, invitation, request_id=request_id)
        raise InvitationAcceptanceError("invitation_expired")
    if not email_verified or not email:
        raise InvitationAcceptanceError("invitation_email_unverified")
    if email.strip().lower() != invitation.email:
        raise InvitationAcceptanceError("invitation_email_mismatch")

    await set_current_tenant_setting(session, invitation.tenant_id)
    user = await session.scalar(select(User).where(User.identity_provider_subject == subject))
    if user is not None:
        if user.status != "active":
            raise InvitationAcceptanceError("user_disabled", actor_user_id=user.id)
        if user.email.lower() != invitation.email:
            raise InvitationAcceptanceError("invitation_email_mismatch")
    else:
        email_owner = await session.scalar(
            select(User).where(func.lower(User.email) == invitation.email)
        )
        if email_owner is not None:
            raise InvitationAcceptanceError("invitation_account_conflict")
        user = User(
            identity_provider_subject=subject,
            email=invitation.email,
            display_name=display_name or invitation.email.split("@", 1)[0],
            status="active",
        )
        try:
            async with session.begin_nested():
                session.add(user)
                await session.flush()
        except IntegrityError:
            raise InvitationAcceptanceError("invitation_conflict") from None

    existing_membership = await session.scalar(
        select(OrganizationMembership.id).where(
            OrganizationMembership.tenant_id == invitation.tenant_id,
            OrganizationMembership.user_id == user.id,
        )
    )
    if existing_membership is not None:
        raise InvitationAcceptanceError("invitation_membership_conflict")

    membership = OrganizationMembership(
        tenant_id=invitation.tenant_id,
        user_id=user.id,
        status="active",
    )
    try:
        async with session.begin_nested():
            session.add(membership)
            await session.flush()
            session.add(
                MembershipRole(
                    tenant_id=invitation.tenant_id,
                    membership_id=membership.id,
                    role_id=invitation.role_id,
                )
            )
            invitation.status = "accepted"
            invitation.accepted_at = now
            await session.flush()
    except IntegrityError:
        raise InvitationAcceptanceError("invitation_conflict") from None

    await _cancel_invitation_emails(session, invitation.id, code="invitation_accepted")
    await _record_invitation_event(
        session,
        invitation,
        action=AuditAction.INVITATION_ACCEPTED,
        actor_user_id=user.id,
        actor_membership_id=membership.id,
        request_id=request_id,
        metadata={
            "email": invitation.email,
            "role_id": str(invitation.role_id),
            "membership_id": str(membership.id),
        },
    )
    return AcceptedInvitation(user=user, invitation=invitation, membership_id=membership.id)
