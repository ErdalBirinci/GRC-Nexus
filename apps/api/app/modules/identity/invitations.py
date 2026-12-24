"""Tenant-scoped invitation lifecycle and invitation-bound OIDC onboarding."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import (
    AuditAction,
    AuditEvent,
    record_audit_event,
    validate_audit_metadata,
)
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import (
    TenantContext,
    set_current_tenant_setting,
    set_current_user_setting,
)
from app.modules.identity.models import (
    MembershipRole,
    OrganizationInvitation,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.identity.schemas import (
    InvitationIssuedRead,
    InvitationRead,
    InvitationStatus,
    RoleRef,
    normalize_invitation_email,
)

INVITATION_LOOKUP_SETTING = "app.invitation_token_hash"


def generate_invitation_token() -> str:
    return secrets.token_urlsafe(32)


def hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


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


def _issue_invitation_token(
    invitation: OrganizationInvitation, *, now: datetime, ttl_seconds: int
) -> str:
    raw_token = generate_invitation_token()
    invitation.status = "pending"
    invitation.token_hash = hash_invitation_token(raw_token)
    invitation.expires_at = now + timedelta(seconds=ttl_seconds)
    invitation.accepted_at = None
    invitation.revoked_at = None
    return raw_token


def _invitation_read(invitation: OrganizationInvitation, role: Role) -> InvitationRead:
    return InvitationRead(
        id=invitation.id,
        email=invitation.email,
        role=RoleRef(id=role.id, name=role.name),
        status=InvitationStatus(invitation.status),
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
            select(OrganizationInvitation, Role)
            .join(Role, Role.id == OrganizationInvitation.role_id)
            .order_by(OrganizationInvitation.created_at.desc(), OrganizationInvitation.id.desc())
        )
    ).all()
    return [_invitation_read(invitation, role) for invitation, role in rows]


async def create_invitation(
    session: AsyncSession,
    context: TenantContext,
    *,
    email: str,
    role_id: uuid.UUID,
    ttl_seconds: int,
) -> InvitationIssuedRead:
    context.require(PermissionCode.USER_MANAGE)
    normalized_email = normalize_invitation_email(email)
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
    invitation = OrganizationInvitation(
        tenant_id=context.organization_id,
        email=normalized_email,
        role_id=role.id,
        invited_by_membership_id=context.membership_id,
    )
    raw_token = _issue_invitation_token(invitation, now=now, ttl_seconds=ttl_seconds)
    session.add(invitation)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "conflict", "A pending invitation already exists for this email."
        ) from None
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.INVITATION_CREATED,
        entity_type="organization_invitation",
        entity_id=invitation.id,
        metadata=_invitation_metadata(invitation),
    )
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
    read = _invitation_read(invitation, role)
    return InvitationIssuedRead(**read.model_dump(), token=raw_token)


async def resend_invitation(
    session: AsyncSession,
    context: TenantContext,
    invitation_id: uuid.UUID,
    *,
    ttl_seconds: int,
) -> InvitationIssuedRead:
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

    raw_token = _issue_invitation_token(invitation, now=now, ttl_seconds=ttl_seconds)
    await session.flush()
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.INVITATION_RESENT,
        entity_type="organization_invitation",
        entity_id=invitation.id,
        metadata=_invitation_metadata(invitation),
    )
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
    read = _invitation_read(invitation, role)
    return InvitationIssuedRead(**read.model_dump(), token=raw_token)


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
    await record_audit_event(
        session,
        context=context,
        action=AuditAction.INVITATION_REVOKED,
        entity_type="organization_invitation",
        entity_id=invitation.id,
        metadata=_invitation_metadata(invitation),
    )
    await session.commit()
    await set_current_tenant_setting(session, context.organization_id)
    await set_current_user_setting(session, context.user.id)
    await session.refresh(invitation)
    return _invitation_read(invitation, role)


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
