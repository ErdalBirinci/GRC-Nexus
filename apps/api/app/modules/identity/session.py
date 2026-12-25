"""OIDC login transactions, server-managed sessions and CSRF protection."""

import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditAction, record_platform_audit_event
from app.core.config import AuthMode, Settings
from app.core.database import get_session
from app.core.errors import AppError, request_id_from
from app.modules.identity.auth import authentication_failed, authentication_required
from app.modules.identity.invitations import (
    InvitationAcceptanceError,
    accept_invitation_for_login,
    hash_invitation_token,
    validate_invitation_token_for_login,
)
from app.modules.identity.models import OidcLoginTransaction, User, UserSession
from app.modules.identity.oidc import (
    OidcClient,
    OidcLoginError,
    OidcUnavailableError,
    generate_opaque_token,
    generate_pkce_pair,
)

CSRF_HEADER = "X-CSRF-Token"
SESSION_TRANSACTION_PATH = "/api/v1/auth"
INVITATION_LOGIN_PATH = "/api/v1/auth/invitation-login"
BOUNCE_WEBHOOK_PATH = "/api/v1/email/bounces"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


@dataclass(frozen=True)
class AuthenticatedSession:
    user_id: uuid.UUID
    subject: str
    email: str
    display_name: str
    session_id: uuid.UUID
    csrf_token: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class CompletedLogin:
    user_id: uuid.UUID
    subject: str
    email: str
    display_name: str
    session_id: uuid.UUID
    session_token: str
    csrf_token: str
    expires_at: datetime


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def source_ip(request: Request) -> str | None:
    if request.client is None or not request.client.host:
        return None
    return request.client.host[:45]


def get_oidc_client(request: Request) -> OidcClient:
    settings = cast(Settings, request.app.state.settings)
    if settings.auth_mode is not AuthMode.OIDC:
        raise AppError(404, "not_found", "The requested resource was not found.")
    client = getattr(request.app.state, "oidc_client", None)
    if not isinstance(client, OidcClient):
        raise AppError(
            503,
            "authentication_unavailable",
            "OIDC authentication is not configured.",
        )
    return client


async def _record_login_failure(
    session: AsyncSession,
    request: Request,
    *,
    reason: str,
    actor_user_id: uuid.UUID | None = None,
) -> None:
    await record_platform_audit_event(
        session,
        action=AuditAction.AUTH_LOGIN_FAILED,
        actor_user_id=actor_user_id,
        entity_type="authentication",
        entity_id=None,
        request_id=request_id_from(request),
        source_ip=source_ip(request),
        metadata={"reason": reason},
    )
    await session.commit()


async def _revoke_user_sessions(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    now: datetime,
    reason: str,
) -> None:
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoked_reason=reason)
    )


async def start_login(
    request: Request,
    session: AsyncSession,
    settings: Settings,
    oidc_client: OidcClient,
    *,
    invitation_token: str | None = None,
) -> tuple[str, str]:
    now = datetime.now(UTC)
    invitation_token_hash = hash_invitation_token(invitation_token) if invitation_token else None
    if invitation_token_hash is not None:
        try:
            await validate_invitation_token_for_login(
                session,
                invitation_token_hash,
                now=now,
                request_id=request_id_from(request),
            )
        except InvitationAcceptanceError as exc:
            await _record_login_failure(session, request, reason=exc.reason)
            raise AppError(
                401,
                "invitation_invalid",
                "The invitation link is invalid or has expired.",
            ) from None
        await session.commit()
    state = generate_opaque_token()
    nonce = generate_opaque_token()
    transaction_token = generate_opaque_token()
    code_verifier, code_challenge = generate_pkce_pair()
    try:
        authorization_url = await oidc_client.authorization_url(
            state=state, nonce=nonce, code_challenge=code_challenge
        )
    except OidcUnavailableError:
        await _record_login_failure(session, request, reason="provider_unavailable")
        raise AppError(
            503,
            "authentication_unavailable",
            "Authentication is currently unavailable.",
        ) from None

    await session.execute(
        delete(OidcLoginTransaction).where(OidcLoginTransaction.expires_at <= now)
    )
    session.add(
        OidcLoginTransaction(
            token_hash=hash_token(transaction_token),
            state_hash=hash_token(state),
            nonce=nonce,
            code_verifier=code_verifier,
            redirect_uri=oidc_client.redirect_uri,
            created_at=now,
            expires_at=now + timedelta(seconds=settings.oidc_transaction_ttl_seconds),
            invitation_token_hash=invitation_token_hash,
        )
    )
    await session.commit()
    return authorization_url, transaction_token


async def complete_login(
    request: Request,
    session: AsyncSession,
    settings: Settings,
    oidc_client: OidcClient,
    *,
    code: str,
    state: str,
    transaction_token: str,
) -> CompletedLogin:
    now = datetime.now(UTC)
    if not transaction_token:
        await _record_login_failure(session, request, reason="invalid_transaction")
        raise authentication_failed()

    transaction = await session.scalar(
        select(OidcLoginTransaction)
        .where(OidcLoginTransaction.token_hash == hash_token(transaction_token))
        .with_for_update()
    )
    if transaction is None:
        await _record_login_failure(session, request, reason="invalid_transaction")
        raise authentication_failed()
    if transaction.consumed_at is not None:
        await _record_login_failure(session, request, reason="transaction_replayed")
        raise authentication_failed()

    transaction.consumed_at = now
    if transaction.expires_at <= now:
        await _record_login_failure(session, request, reason="transaction_expired")
        raise authentication_failed()
    if not state or not code:
        await _record_login_failure(session, request, reason="invalid_callback")
        raise authentication_failed()
    if not hmac.compare_digest(hash_token(state), transaction.state_hash):
        await _record_login_failure(session, request, reason="state_mismatch")
        raise authentication_failed()

    try:
        id_token = await oidc_client.exchange_code(
            code=code, code_verifier=transaction.code_verifier
        )
        identity = await oidc_client.validate_id_token(id_token, expected_nonce=transaction.nonce)
    except OidcUnavailableError:
        await _record_login_failure(session, request, reason="provider_unavailable")
        raise AppError(
            503,
            "authentication_unavailable",
            "Authentication is currently unavailable.",
        ) from None
    except OidcLoginError:
        await _record_login_failure(session, request, reason="token_validation_failed")
        raise authentication_failed() from None

    user: User
    if transaction.invitation_token_hash is not None:
        try:
            accepted = await accept_invitation_for_login(
                session,
                token_hash=transaction.invitation_token_hash,
                subject=identity.subject,
                email=identity.email,
                email_verified=identity.email_verified,
                display_name=identity.display_name,
                request_id=request_id_from(request),
                now=now,
            )
            user = accepted.user
        except InvitationAcceptanceError as exc:
            if exc.reason == "user_disabled" and exc.actor_user_id is not None:
                await _revoke_user_sessions(
                    session, exc.actor_user_id, now=now, reason="user_disabled"
                )
            await _record_login_failure(
                session,
                request,
                reason=exc.reason,
                actor_user_id=exc.actor_user_id,
            )
            raise authentication_failed() from None
    else:
        existing_user = await session.scalar(
            select(User).where(User.identity_provider_subject == identity.subject)
        )
        if existing_user is None:
            await _record_login_failure(session, request, reason="user_not_found")
            raise authentication_failed()
        if existing_user.status != "active":
            await _revoke_user_sessions(session, existing_user.id, now=now, reason="user_disabled")
            await _record_login_failure(
                session, request, reason="user_disabled", actor_user_id=existing_user.id
            )
            raise authentication_failed()
        user = existing_user

    session_token = generate_opaque_token()
    csrf_token = generate_opaque_token()
    expires_at = now + timedelta(seconds=settings.session_absolute_timeout_seconds)
    user_session = UserSession(
        user_id=user.id,
        token_hash=hash_token(session_token),
        csrf_token=csrf_token,
        created_at=now,
        last_seen_at=now,
        expires_at=expires_at,
    )
    session.add(user_session)
    await session.flush()
    await record_platform_audit_event(
        session,
        action=AuditAction.AUTH_LOGIN_SUCCEEDED,
        actor_user_id=user.id,
        entity_type="user_session",
        entity_id=user_session.id,
        request_id=request_id_from(request),
        source_ip=source_ip(request),
        metadata={"method": "oidc"},
    )
    await session.commit()
    return CompletedLogin(
        user_id=user.id,
        subject=user.identity_provider_subject,
        email=user.email,
        display_name=user.display_name,
        session_id=user_session.id,
        session_token=session_token,
        csrf_token=csrf_token,
        expires_at=expires_at,
    )


async def resolve_oidc_session(
    request: Request, session: AsyncSession, settings: Settings
) -> AuthenticatedSession:
    cached = getattr(request.state, "oidc_session_auth", None)
    if isinstance(cached, AuthenticatedSession):
        return cached
    if settings.auth_mode is not AuthMode.OIDC:
        raise authentication_required()

    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token or len(raw_token) > 512:
        raise authentication_required()
    row = (
        await session.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(UserSession.token_hash == hash_token(raw_token))
        )
    ).one_or_none()
    if row is None:
        raise authentication_required()
    user_session, user = row
    now = datetime.now(UTC)
    if user_session.revoked_at is not None:
        raise authentication_required()
    if now >= user_session.expires_at:
        user_session.revoked_at = now
        user_session.revoked_reason = "expired"
        await session.commit()
        raise authentication_required()
    if now - user_session.last_seen_at >= timedelta(seconds=settings.session_idle_timeout_seconds):
        user_session.revoked_at = now
        user_session.revoked_reason = "idle_timeout"
        await session.commit()
        raise authentication_required()
    if user.status != "active":
        await _revoke_user_sessions(session, user.id, now=now, reason="user_disabled")
        await session.commit()
        raise authentication_required()

    user_session.last_seen_at = now
    await session.commit()
    auth = AuthenticatedSession(
        user_id=user.id,
        subject=user.identity_provider_subject,
        email=user.email,
        display_name=user.display_name,
        session_id=user_session.id,
        csrf_token=user_session.csrf_token,
        created_at=user_session.created_at,
        last_seen_at=user_session.last_seen_at,
        expires_at=user_session.expires_at,
    )
    request.state.oidc_session_auth = auth
    return auth


async def get_oidc_session(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthenticatedSession:
    settings = cast(Settings, request.app.state.settings)
    return await resolve_oidc_session(request, session, settings)


async def csrf_protection(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    settings = cast(Settings, request.app.state.settings)
    if settings.auth_mode is not AuthMode.OIDC:
        return
    if request.method.upper() in SAFE_METHODS or request.url.path in {
        INVITATION_LOGIN_PATH,
        BOUNCE_WEBHOOK_PATH,
    }:
        return
    auth = await resolve_oidc_session(request, session, settings)
    header = request.headers.get(CSRF_HEADER, "")
    if not header or not hmac.compare_digest(header, auth.csrf_token):
        raise AppError(403, "csrf_failed", "CSRF validation failed.")


async def logout(
    request: Request,
    session: AsyncSession,
    settings: Settings,
    auth: AuthenticatedSession,
) -> str:
    now = datetime.now(UTC)
    user_session = await session.get(UserSession, auth.session_id)
    if user_session is not None and user_session.revoked_at is None:
        user_session.revoked_at = now
        user_session.revoked_reason = "logout"
        await record_platform_audit_event(
            session,
            action=AuditAction.AUTH_LOGOUT,
            actor_user_id=auth.user_id,
            entity_type="user_session",
            entity_id=user_session.id,
            request_id=request_id_from(request),
            source_ip=source_ip(request),
            metadata={"method": "oidc"},
        )
        await session.commit()
    return settings.oidc_post_logout_redirect
