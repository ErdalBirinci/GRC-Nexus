"""PostgreSQL integration tests for OIDC login, sessions, CSRF and audit."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app
from app.modules.identity.invitation_email_worker import InvitationEmailWorker
from app.modules.identity.invitations import hash_invitation_token
from app.modules.identity.models import (
    InvitationEmailOutbox,
    MembershipRole,
    OidcLoginTransaction,
    OrganizationInvitation,
    OrganizationMembership,
    Role,
    User,
    UserSession,
)
from app.modules.identity.oidc import OidcClient
from app.modules.identity.session import hash_token
from tests.email_fake import RecordingEmailSender, invitation_token_from_email
from tests.oidc_fake import FakeOidcProvider

pytestmark = pytest.mark.integration


def oidc_settings(database_url: str, provider: FakeOidcProvider, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "app_env": AppEnvironment.TEST,
        "auth_mode": AuthMode.OIDC,
        "database_url": database_url,
        "cors_origins": "http://allowed.example",
        "log_level": "WARNING",
        "api_docs_enabled": False,
        "oidc_issuer_url": provider.issuer,
        "oidc_client_id": provider.client_id,
        "oidc_client_secret": provider.client_secret,
        "oidc_redirect_uri": "http://app.test/api/v1/auth/callback",
        "oidc_post_login_redirect": "/app",
        "oidc_post_logout_redirect": "/logged-out",
        "session_cookie_secure": False,
        "session_idle_timeout_seconds": 60,
        "session_absolute_timeout_seconds": 3600,
        "oidc_transaction_ttl_seconds": 60,
        "bounce_webhook_secret": "synthetic-bounce-secret",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@dataclass
class OidcTestContext:
    app: FastAPI
    client: httpx.AsyncClient
    provider: FakeOidcProvider
    settings: Settings
    owner_session_factory: async_sessionmaker[AsyncSession]
    email_sender: RecordingEmailSender
    email_worker: InvitationEmailWorker


@pytest.fixture
async def oidc_context(
    app_database_url: str,
    owner_session_factory: async_sessionmaker[AsyncSession],
    phase1_data: dict[str, object],
    email_sender: RecordingEmailSender,
) -> AsyncIterator[OidcTestContext]:
    assert phase1_data
    provider = FakeOidcProvider()
    settings = oidc_settings(app_database_url, provider)
    application = create_app(settings)
    email_worker = InvitationEmailWorker(application.state.session_factory, email_sender, settings)
    application.state.email_worker = email_worker
    original_oidc_client = application.state.oidc_client
    if isinstance(original_oidc_client, OidcClient):
        await original_oidc_client.aclose()
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(provider.handle))
    oidc_client = OidcClient(settings, http_client)
    application.state.oidc_client = oidc_client
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://app.test") as client:
        try:
            yield OidcTestContext(
                app=application,
                client=client,
                provider=provider,
                settings=settings,
                owner_session_factory=owner_session_factory,
                email_sender=email_sender,
                email_worker=email_worker,
            )
        finally:
            await oidc_client.aclose()
            await application.state.engine.dispose()


def new_client(context: OidcTestContext) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=context.app),
        base_url="http://app.test",
    )


def set_cookie_value(response: httpx.Response, name: str) -> str | None:
    for header in response.headers.get_list("set-cookie"):
        first = header.split(";", 1)[0]
        cookie_name, separator, value = first.partition("=")
        if separator and cookie_name.strip() == name:
            return value.strip('"')
    return None


def set_cookie_headers(response: httpx.Response, name: str) -> list[str]:
    return [
        header
        for header in response.headers.get_list("set-cookie")
        if header.split("=", 1)[0].strip() == name
    ]


async def begin_login(
    context: OidcTestContext, subject: str = "dev-acme-admin"
) -> tuple[httpx.Response, str, str]:
    response = await context.client.get("/api/v1/auth/login")
    assert response.status_code == 302
    code, state = context.provider.authorize(response.headers["location"], subject=subject)
    return response, code, state


async def complete_login(
    context: OidcTestContext, subject: str = "dev-acme-admin"
) -> httpx.Response:
    _, code, state = await begin_login(context, subject)
    response = await context.client.get(
        "/api/v1/auth/callback", params={"code": code, "state": state}
    )
    assert response.status_code == 303
    return response


async def create_invitation_as_admin(
    context: OidcTestContext,
    *,
    organization_id: object,
    role_id: object,
    email: str,
) -> tuple[dict[str, object], str]:
    await complete_login(context, subject="dev-acme-admin")
    session_response = await context.client.get("/api/v1/auth/session")
    assert session_response.status_code == 200
    csrf_token = session_response.json()["csrf_token"]
    response = await context.client.post(
        f"/api/v1/organizations/{organization_id}/invitations",
        json={"email": email, "role_id": str(role_id)},
        headers={"X-CSRF-Token": csrf_token},
    )
    assert response.status_code == 201
    assert context.email_sender.messages == []
    assert await context.email_worker.process_next() is True
    body = response.json()
    assert "token" not in body
    token = invitation_token_from_email(context.email_sender.messages[-1])
    assert token not in response.text
    return body, token


async def platform_events(
    context: OidcTestContext,
) -> list[AuditEvent]:
    async with context.owner_session_factory() as session:
        return list(
            await session.scalars(
                select(AuditEvent)
                .where(AuditEvent.tenant_id.is_(None))
                .order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
            )
        )


@pytest.mark.asyncio
async def test_full_oidc_login_session_csrf_and_logout_flow(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    users = phase1_data["users"]
    assert isinstance(organizations, dict)
    assert isinstance(users, dict)
    org_a = organizations["synthetic-acme"]

    assert (await oidc_context.client.get("/api/v1/auth/session")).status_code == 401
    assert (await oidc_context.client.get("/api/v1/organizations")).status_code == 401

    login_response, code, state = await begin_login(oidc_context)
    location = login_response.headers["location"]
    assert location.startswith(oidc_context.provider.authorization_endpoint)
    assert "response_type=code" in location
    assert "code_challenge_method=S256" in location
    assert "client_id=grc-nexus-test-client" in location
    transaction_value = set_cookie_value(login_response, "grc_oidc_tx")
    assert transaction_value is not None
    transaction_cookie_headers = set_cookie_headers(login_response, "grc_oidc_tx")
    assert len(transaction_cookie_headers) == 1
    assert "httponly" in transaction_cookie_headers[0].lower()
    assert "samesite=lax" in transaction_cookie_headers[0].lower()
    assert "path=/api/v1/auth" in transaction_cookie_headers[0].lower()
    assert transaction_value not in location

    callback = await oidc_context.client.get(
        "/api/v1/auth/callback", params={"code": code, "state": state}
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "/app"
    assert callback.headers["cache-control"] == "no-store"
    assert set_cookie_value(callback, "grc_oidc_tx") == ""
    session_token = set_cookie_value(callback, "grc_session")
    assert session_token is not None
    session_cookie_headers = set_cookie_headers(callback, "grc_session")
    assert len(session_cookie_headers) == 1
    assert "httponly" in session_cookie_headers[0].lower()
    assert "samesite=lax" in session_cookie_headers[0].lower()
    assert "path=/" in session_cookie_headers[0].lower()
    assert "secure" not in session_cookie_headers[0].lower()
    assert "grc_oidc_tx" not in oidc_context.client.cookies

    async with oidc_context.owner_session_factory() as session:
        stored = await session.scalar(select(UserSession))
        assert stored is not None
        assert stored.token_hash == hash_token(session_token)
        assert stored.token_hash != session_token
        assert stored.user_id == users["dev-acme-admin"]
        assert stored.revoked_at is None
        session_row_id = stored.id
        transaction = await session.scalar(select(OidcLoginTransaction))
        assert transaction is not None
        assert transaction.consumed_at is not None
        assert transaction.token_hash == hash_token(transaction_value)
        assert transaction.token_hash != transaction_value

    session_response = await oidc_context.client.get("/api/v1/auth/session")
    assert session_response.status_code == 200
    assert session_response.headers["cache-control"] == "no-store"
    session_body = session_response.json()
    assert session_body["user"] == {
        "id": str(users["dev-acme-admin"]),
        "subject": "dev-acme-admin",
        "email": "admin@synthetic-acme.test",
        "display_name": "Acme Synthetic Administrator",
    }
    csrf_token = session_body["csrf_token"]
    assert csrf_token
    assert csrf_token != session_token
    assert session_body["expires_at"]

    organization_list = await oidc_context.client.get("/api/v1/organizations")
    assert organization_list.status_code == 200
    assert [item["slug"] for item in organization_list.json()["items"]] == ["synthetic-acme"]

    payload = {"name": "Synthetic Acme OIDC"}
    missing_csrf = await oidc_context.client.patch(f"/api/v1/organizations/{org_a}", json=payload)
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["error"]["code"] == "csrf_failed"
    wrong_csrf = await oidc_context.client.patch(
        f"/api/v1/organizations/{org_a}",
        json=payload,
        headers={"X-CSRF-Token": "not-the-token"},
    )
    assert wrong_csrf.status_code == 403
    assert wrong_csrf.json()["error"]["code"] == "csrf_failed"
    updated = await oidc_context.client.patch(
        f"/api/v1/organizations/{org_a}",
        json=payload,
        headers={"X-CSRF-Token": csrf_token},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Synthetic Acme OIDC"

    tenant_audit = await oidc_context.client.get(f"/api/v1/organizations/{org_a}/audit-events")
    assert tenant_audit.status_code == 200
    assert [event["action"] for event in tenant_audit.json()["items"]] == ["organization.updated"]

    no_csrf_logout = await oidc_context.client.post("/api/v1/auth/logout")
    assert no_csrf_logout.status_code == 403
    assert no_csrf_logout.json()["error"]["code"] == "csrf_failed"
    logout_response = await oidc_context.client.post(
        "/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_token}
    )
    assert logout_response.status_code == 200
    assert logout_response.json() == {
        "status": "logged_out",
        "redirect_url": "/logged-out",
    }
    assert set_cookie_value(logout_response, "grc_session") == ""
    assert "grc_session" not in oidc_context.client.cookies
    assert (await oidc_context.client.get("/api/v1/auth/session")).status_code == 401
    assert (await oidc_context.client.get("/api/v1/organizations")).status_code == 401

    async with oidc_context.owner_session_factory() as session:
        stored_after = await session.get(UserSession, session_row_id)
        assert stored_after is not None
        assert stored_after.revoked_at is not None
        assert stored_after.revoked_reason == "logout"

    events = await platform_events(oidc_context)
    actions = [event.action for event in events]
    assert "auth.login_succeeded" in actions
    assert "auth.logout" in actions
    success = next(event for event in events if event.action == "auth.login_succeeded")
    assert success.tenant_id is None
    assert success.actor_membership_id is None
    assert success.actor_user_id == users["dev-acme-admin"]
    assert success.safe_metadata == {"method": "oidc"}
    logout_event = next(event for event in events if event.action == "auth.logout")
    assert logout_event.tenant_id is None
    assert logout_event.actor_user_id == users["dev-acme-admin"]
    assert logout_event.entity_id == session_row_id
    assert logout_event.safe_metadata == {"method": "oidc"}


@pytest.mark.asyncio
async def test_callback_replay_and_invalid_state_are_rejected_without_session(
    oidc_context: OidcTestContext,
) -> None:
    login_response, code, state = await begin_login(oidc_context)
    transaction_value = set_cookie_value(login_response, "grc_oidc_tx")
    assert transaction_value is not None
    callback = await oidc_context.client.get(
        "/api/v1/auth/callback", params={"code": code, "state": state}
    )
    assert callback.status_code == 303

    async with new_client(oidc_context) as replay_client:
        replay = await replay_client.get(
            "/api/v1/auth/callback",
            params={"code": code, "state": state},
            headers={"Cookie": f"grc_oidc_tx={transaction_value}"},
        )
        assert replay.status_code == 401
        assert replay.json()["error"]["code"] == "authentication_failed"

    oidc_context.client.cookies.clear()
    _, code_two, _ = await begin_login(oidc_context)
    bad_state = await oidc_context.client.get(
        "/api/v1/auth/callback", params={"code": code_two, "state": "tampered-state"}
    )
    assert bad_state.status_code == 401
    assert bad_state.json()["error"]["code"] == "authentication_failed"
    assert "grc_session" not in oidc_context.client.cookies

    async with oidc_context.owner_session_factory() as session:
        sessions = (await session.scalars(select(UserSession))).all()
        assert len(sessions) == 1
        transactions = (await session.scalars(select(OidcLoginTransaction))).all()
        assert all(transaction.consumed_at is not None for transaction in transactions)

    failure_events = [
        event
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_failed"
    ]
    reasons = {event.safe_metadata.get("reason") for event in failure_events}
    assert "transaction_replayed" in reasons
    assert "state_mismatch" in reasons
    assert all(event.actor_user_id is None for event in failure_events)


@pytest.mark.asyncio
async def test_expired_transaction_and_token_validation_failure_are_rejected(
    oidc_context: OidcTestContext,
) -> None:
    _, code, state = await begin_login(oidc_context)
    now = datetime.now(UTC)
    async with oidc_context.owner_session_factory() as session:
        await session.execute(
            update(OidcLoginTransaction).values(
                created_at=now - timedelta(minutes=5),
                expires_at=now - timedelta(minutes=1),
            )
        )
        await session.commit()
    expired = await oidc_context.client.get(
        "/api/v1/auth/callback", params={"code": code, "state": state}
    )
    assert expired.status_code == 401
    assert "grc_session" not in oidc_context.client.cookies

    oidc_context.provider.claims_override = {"nonce": "wrong-nonce"}
    _, code_two, state_two = await begin_login(oidc_context)
    invalid_token = await oidc_context.client.get(
        "/api/v1/auth/callback", params={"code": code_two, "state": state_two}
    )
    assert invalid_token.status_code == 401
    assert invalid_token.json()["error"]["code"] == "authentication_failed"
    assert "grc_session" not in oidc_context.client.cookies

    async with oidc_context.owner_session_factory() as session:
        assert (await session.scalars(select(UserSession))).all() == []
    failure_events = [
        event
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_failed"
    ]
    reasons = {event.safe_metadata.get("reason") for event in failure_events}
    assert "transaction_expired" in reasons
    assert "token_validation_failed" in reasons


@pytest.mark.asyncio
async def test_unknown_and_disabled_users_cannot_login(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    users = phase1_data["users"]
    assert isinstance(users, dict)

    _, unknown_code, unknown_state = await begin_login(
        oidc_context, subject="synthetic-unknown-user"
    )
    unknown = await oidc_context.client.get(
        "/api/v1/auth/callback",
        params={"code": unknown_code, "state": unknown_state},
    )
    assert unknown.status_code == 401
    assert "grc_session" not in oidc_context.client.cookies

    oidc_context.client.cookies.clear()
    await complete_login(oidc_context, subject="dev-acme-member")
    member_session_token = oidc_context.client.cookies.get("grc_session")
    assert member_session_token is not None
    async with oidc_context.owner_session_factory() as session:
        await session.execute(
            update(User)
            .where(User.identity_provider_subject == "dev-acme-member")
            .values(status="disabled")
        )
        await session.commit()
    denied = await oidc_context.client.get("/api/v1/organizations")
    assert denied.status_code == 401
    async with oidc_context.owner_session_factory() as session:
        member_session = await session.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(member_session_token))
        )
        assert member_session is not None
        assert member_session.revoked_at is not None
        assert member_session.revoked_reason == "user_disabled"

    oidc_context.client.cookies.clear()
    _, disabled_code, disabled_state = await begin_login(oidc_context, subject="dev-acme-member")
    disabled = await oidc_context.client.get(
        "/api/v1/auth/callback",
        params={"code": disabled_code, "state": disabled_state},
    )
    assert disabled.status_code == 401
    assert "grc_session" not in oidc_context.client.cookies

    failure_events = [
        event
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_failed"
    ]
    reasons = {event.safe_metadata.get("reason") for event in failure_events}
    assert "user_not_found" in reasons
    assert "user_disabled" in reasons
    disabled_event = next(
        event for event in failure_events if event.safe_metadata.get("reason") == "user_disabled"
    )
    assert disabled_event.actor_user_id == users["dev-acme-member"]


@pytest.mark.asyncio
async def test_idle_and_absolute_session_timeouts_revoke_sessions(
    oidc_context: OidcTestContext,
) -> None:
    await complete_login(oidc_context)
    first_session_token = oidc_context.client.cookies.get("grc_session")
    assert first_session_token is not None
    now = datetime.now(UTC)
    async with oidc_context.owner_session_factory() as session:
        await session.execute(
            update(UserSession)
            .where(UserSession.token_hash == hash_token(first_session_token))
            .values(last_seen_at=now - timedelta(seconds=120))
        )
        await session.commit()
    idle = await oidc_context.client.get("/api/v1/auth/session")
    assert idle.status_code == 401
    async with oidc_context.owner_session_factory() as session:
        first_session = await session.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(first_session_token))
        )
        assert first_session is not None
        assert first_session.revoked_reason == "idle_timeout"

    oidc_context.client.cookies.clear()
    await complete_login(oidc_context)
    second_session_token = oidc_context.client.cookies.get("grc_session")
    assert second_session_token is not None
    async with oidc_context.owner_session_factory() as session:
        await session.execute(
            update(UserSession)
            .where(UserSession.token_hash == hash_token(second_session_token))
            .values(
                created_at=now - timedelta(hours=2),
                expires_at=now - timedelta(seconds=1),
            )
        )
        await session.commit()
    absolute = await oidc_context.client.get("/api/v1/auth/session")
    assert absolute.status_code == 401
    async with oidc_context.owner_session_factory() as session:
        second_session = await session.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(second_session_token))
        )
        assert second_session is not None
        assert second_session.revoked_reason == "expired"


@pytest.mark.asyncio
async def test_provider_unavailable_fails_closed_with_503(
    oidc_context: OidcTestContext,
) -> None:
    oidc_context.provider.fail_requests = True
    login_unavailable = await oidc_context.client.get("/api/v1/auth/login")
    assert login_unavailable.status_code == 503
    assert login_unavailable.json()["error"]["code"] == "authentication_unavailable"
    assert "grc_oidc_tx" not in oidc_context.client.cookies

    oidc_context.provider.fail_requests = False
    _, code, state = await begin_login(oidc_context)
    oidc_context.provider.fail_requests = True
    unavailable = await oidc_context.client.get(
        "/api/v1/auth/callback", params={"code": code, "state": state}
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "authentication_unavailable"
    assert "grc_session" not in oidc_context.client.cookies

    async with oidc_context.owner_session_factory() as session:
        assert (await session.scalars(select(UserSession))).all() == []
    failure_events = [
        event
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_failed"
    ]
    assert failure_events
    assert all(
        event.safe_metadata.get("reason") == "provider_unavailable" for event in failure_events
    )


@pytest.mark.asyncio
async def test_tampered_session_cookie_is_rejected(oidc_context: OidcTestContext) -> None:
    async with new_client(oidc_context) as tampered_client:
        session = await tampered_client.get(
            "/api/v1/auth/session",
            headers={"Cookie": "grc_session=not-a-real-session-token"},
        )
        assert session.status_code == 401
        csrf = await tampered_client.post(
            "/api/v1/auth/logout",
            headers={
                "Cookie": "grc_session=not-a-real-session-token",
                "X-CSRF-Token": "anything",
            },
        )
        assert csrf.status_code == 401


@pytest.mark.asyncio
async def test_platform_auth_audit_policy_allows_only_auth_actions(
    app_database_url: str,
) -> None:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=app_database_url,
        log_level="WARNING",
    )
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            session.add(
                AuditEvent(
                    tenant_id=None,
                    actor_user_id=None,
                    actor_membership_id=None,
                    action="auth.login_failed",
                    entity_type="authentication",
                    entity_id=None,
                    occurred_at=datetime.now(UTC),
                    safe_metadata={"reason": "invalid_transaction"},
                )
            )
            await session.commit()

        async with session_factory() as session:
            session.add(
                AuditEvent(
                    tenant_id=None,
                    actor_user_id=None,
                    actor_membership_id=None,
                    action="auth.unapproved",
                    entity_type="authentication",
                    entity_id=None,
                    occurred_at=datetime.now(UTC),
                )
            )
            with pytest.raises(DBAPIError):
                await session.flush()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_non_oidc_modes_reject_oidc_routes(app_database_url: str) -> None:
    for auth_mode in (AuthMode.DISABLED, AuthMode.DEV):
        settings = Settings(
            _env_file=None,
            app_env=AppEnvironment.TEST,
            auth_mode=auth_mode,
            database_url=app_database_url,
            log_level="WARNING",
            api_docs_enabled=False,
        )
        application = create_app(settings)
        transport = httpx.ASGITransport(app=application)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://app.test") as client:
                login = await client.get("/api/v1/auth/login")
                callback = await client.get("/api/v1/auth/callback")
                session = await client.get("/api/v1/auth/session")
                logout = await client.post("/api/v1/auth/logout")
        finally:
            await application.state.engine.dispose()

        assert login.status_code == 404
        assert callback.status_code == 404
        assert session.status_code == 401
        assert logout.status_code == 401


@pytest.mark.asyncio
async def test_invitation_login_provisions_user_membership_role_and_is_single_use(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    invitation, invite_token = await create_invitation_as_admin(
        oidc_context,
        organization_id=org_a,
        role_id=auditor_role_id,
        email="new.hire@example.test",
    )
    invitation_id = invitation["id"]
    assert isinstance(invitation_id, str)
    assert isinstance(invite_token, str)
    assert len(oidc_context.email_sender.messages) == 1
    invitation_email = oidc_context.email_sender.messages[0]
    assert invitation_email.recipient == "new.hire@example.test"
    assert f"/invitations/accept#token={invite_token}" in invitation_email.text_body

    oidc_context.client.cookies.clear()
    oidc_context.provider.identity_claims["invitee-subject"] = {
        "email": "new.hire@example.test",
        "email_verified": True,
        "name": "New Hire",
    }
    start = await oidc_context.client.post(
        "/api/v1/auth/invitation-login", json={"token": invite_token}
    )
    assert start.status_code == 200
    assert invite_token not in start.text
    authorization_url = start.json()["authorization_url"]
    code, state = oidc_context.provider.authorize(authorization_url, subject="invitee-subject")
    callback = await oidc_context.client.get(
        "/api/v1/auth/callback", params={"code": code, "state": state}
    )
    assert callback.status_code == 303
    assert set_cookie_value(callback, "grc_session") is not None

    session_response = await oidc_context.client.get("/api/v1/auth/session")
    assert session_response.status_code == 200
    session_user = session_response.json()["user"]
    assert session_user["subject"] == "invitee-subject"
    assert session_user["email"] == "new.hire@example.test"
    assert session_user["display_name"] == "New Hire"
    new_user_id = uuid.UUID(session_user["id"])

    async with oidc_context.owner_session_factory() as session:
        user = await session.get(User, new_user_id)
        assert user is not None
        assert user.status == "active"
        membership = await session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == org_a,
                OrganizationMembership.user_id == new_user_id,
            )
        )
        assert membership is not None
        assert membership.status == "active"
        role_links = list(
            await session.scalars(
                select(MembershipRole).where(MembershipRole.membership_id == membership.id)
            )
        )
        assert [link.role_id for link in role_links] == [auditor_role_id]
        stored = await session.get(OrganizationInvitation, uuid.UUID(invitation_id))
        assert stored is not None
        assert stored.status == "accepted"
        assert stored.accepted_at is not None
        assert stored.token_hash == hash_invitation_token(invite_token)
        assert stored.token_hash != invite_token
        transaction = await session.scalar(
            select(OidcLoginTransaction).order_by(OidcLoginTransaction.created_at.desc())
        )
        assert transaction is not None
        assert transaction.invitation_token_hash == hash_invitation_token(invite_token)
        accepted_events = list(
            await session.scalars(
                select(AuditEvent).where(AuditEvent.action == "invitation.accepted")
            )
        )
        assert len(accepted_events) == 1
        accepted_event = accepted_events[0]
        assert accepted_event.tenant_id == org_a
        assert accepted_event.actor_user_id == new_user_id
        assert accepted_event.actor_membership_id == membership.id
        assert accepted_event.entity_id == uuid.UUID(invitation_id)
        assert accepted_event.safe_metadata == {
            "email": "new.hire@example.test",
            "role_id": str(auditor_role_id),
            "membership_id": str(membership.id),
        }
        assert invite_token not in str(accepted_event.safe_metadata)

    success_events = [
        event
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_succeeded"
    ]
    assert any(event.actor_user_id == new_user_id for event in success_events)

    async with new_client(oidc_context) as replay_client:
        replay_start = await replay_client.post(
            "/api/v1/auth/invitation-login", json={"token": invite_token}
        )
        assert replay_start.status_code == 401
        assert replay_start.json()["error"]["code"] == "invitation_invalid"
        assert "grc_oidc_tx" not in replay_client.cookies
        whitespace = await replay_client.post(
            "/api/v1/auth/invitation-login", json={"token": " " * 32}
        )
        assert whitespace.status_code == 422

    async with oidc_context.owner_session_factory() as session:
        memberships = list(
            await session.scalars(
                select(OrganizationMembership).where(OrganizationMembership.user_id == new_user_id)
            )
        )
        assert len(memberships) == 1
        sessions = list(
            await session.scalars(select(UserSession).where(UserSession.user_id == new_user_id))
        )
        assert len(sessions) == 1
    failure_reasons = {
        event.safe_metadata.get("reason")
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_failed"
    }
    assert "invitation_invalid" in failure_reasons


@pytest.mark.asyncio
async def test_invitation_login_rejects_unverified_and_mismatched_email(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    invitation, invite_token = await create_invitation_as_admin(
        oidc_context,
        organization_id=org_a,
        role_id=member_role_id,
        email="target@example.test",
    )
    assert isinstance(invite_token, str)
    invitation_id = uuid.UUID(str(invitation["id"]))

    for subject, claims in (
        (
            "unverified-subject",
            {"email": "target@example.test", "email_verified": False, "name": "Unverified"},
        ),
        (
            "mismatch-subject",
            {"email": "other@example.test", "email_verified": True, "name": "Mismatch"},
        ),
    ):
        oidc_context.provider.identity_claims[subject] = claims
        async with new_client(oidc_context) as invitee_client:
            start = await invitee_client.post(
                "/api/v1/auth/invitation-login", json={"token": invite_token}
            )
            assert start.status_code == 200
            code, state = oidc_context.provider.authorize(
                start.json()["authorization_url"], subject=subject
            )
            callback = await invitee_client.get(
                "/api/v1/auth/callback", params={"code": code, "state": state}
            )
            assert callback.status_code == 401
            assert "grc_session" not in invitee_client.cookies

    async with oidc_context.owner_session_factory() as session:
        stored = await session.get(OrganizationInvitation, invitation_id)
        assert stored is not None
        assert stored.status == "pending"
        users = list(
            await session.scalars(
                select(User).where(
                    User.identity_provider_subject.in_(["unverified-subject", "mismatch-subject"])
                )
            )
        )
        assert users == []
        accepted = list(
            await session.scalars(
                select(AuditEvent).where(AuditEvent.action == "invitation.accepted")
            )
        )
        assert accepted == []
    reasons = {
        event.safe_metadata.get("reason")
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_failed"
    }
    assert "invitation_email_unverified" in reasons
    assert "invitation_email_mismatch" in reasons


@pytest.mark.asyncio
async def test_expired_invitation_login_is_rejected_and_audited(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    invitation, invite_token = await create_invitation_as_admin(
        oidc_context,
        organization_id=org_a,
        role_id=member_role_id,
        email="late@example.test",
    )
    assert isinstance(invite_token, str)
    invitation_id = uuid.UUID(str(invitation["id"]))
    now = datetime.now(UTC)
    async with oidc_context.owner_session_factory() as session:
        await session.execute(
            update(OrganizationInvitation)
            .where(OrganizationInvitation.id == invitation_id)
            .values(
                created_at=now - timedelta(hours=2),
                expires_at=now - timedelta(hours=1),
            )
        )
        await session.commit()

    oidc_context.provider.identity_claims["late-subject"] = {
        "email": "late@example.test",
        "email_verified": True,
        "name": "Late User",
    }
    codes_before = set(oidc_context.provider.codes)
    async with new_client(oidc_context) as invitee_client:
        start = await invitee_client.post(
            "/api/v1/auth/invitation-login", json={"token": invite_token}
        )
        assert start.status_code == 401
        assert start.json()["error"]["code"] == "invitation_invalid"
        assert "grc_oidc_tx" not in invitee_client.cookies
        assert "grc_session" not in invitee_client.cookies
        assert set(oidc_context.provider.codes) == codes_before

    async with oidc_context.owner_session_factory() as session:
        stored = await session.get(OrganizationInvitation, invitation_id)
        assert stored is not None
        assert stored.status == "expired"
        assert stored.accepted_at is None
        late_user = await session.scalar(
            select(User).where(User.identity_provider_subject == "late-subject")
        )
        assert late_user is None
        expired_events = list(
            await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "invitation.expired",
                    AuditEvent.entity_id == invitation_id,
                )
            )
        )
        assert len(expired_events) == 1
        expired_event = expired_events[0]
        assert expired_event.tenant_id == org_a
        assert expired_event.actor_membership_id is not None
        assert expired_event.safe_metadata == {
            "email": "late@example.test",
            "role_id": str(member_role_id),
        }
    reasons = {
        event.safe_metadata.get("reason")
        for event in await platform_events(oidc_context)
        if event.action == "auth.login_failed"
    }
    assert "invitation_expired" in reasons


@pytest.mark.asyncio
async def test_existing_user_can_accept_invitation_for_another_organization(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    users = phase1_data["users"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(users, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    globex_admin_id = users["dev-globex-admin"]
    invitation, invite_token = await create_invitation_as_admin(
        oidc_context,
        organization_id=org_a,
        role_id=member_role_id,
        email="admin@synthetic-globex.test",
    )
    assert isinstance(invite_token, str)

    oidc_context.provider.identity_claims["dev-globex-admin"] = {
        "email": "admin@synthetic-globex.test",
        "email_verified": True,
        "name": "Globex Synthetic Administrator",
    }
    async with new_client(oidc_context) as invitee_client:
        start = await invitee_client.post(
            "/api/v1/auth/invitation-login", json={"token": invite_token}
        )
        assert start.status_code == 200
        code, state = oidc_context.provider.authorize(
            start.json()["authorization_url"], subject="dev-globex-admin"
        )
        callback = await invitee_client.get(
            "/api/v1/auth/callback", params={"code": code, "state": state}
        )
        assert callback.status_code == 303
        listed = await invitee_client.get("/api/v1/organizations")
        assert listed.status_code == 200
        assert {item["slug"] for item in listed.json()["items"]} == {
            "synthetic-acme",
            "synthetic-globex",
        }

    async with oidc_context.owner_session_factory() as session:
        new_users = list(
            await session.scalars(
                select(User).where(User.identity_provider_subject == "dev-globex-admin")
            )
        )
        assert [user.id for user in new_users] == [globex_admin_id]
        membership = await session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.tenant_id == org_a,
                OrganizationMembership.user_id == globex_admin_id,
            )
        )
        assert membership is not None
        role_links = list(
            await session.scalars(
                select(MembershipRole).where(MembershipRole.membership_id == membership.id)
            )
        )
        assert [link.role_id for link in role_links] == [member_role_id]
        role = await session.get(Role, member_role_id)
        assert role is not None
        accepted_event = await session.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "invitation.accepted",
                AuditEvent.actor_user_id == globex_admin_id,
            )
        )
        assert accepted_event is not None
        assert accepted_event.actor_membership_id == membership.id


@pytest.mark.asyncio
async def test_rotated_old_token_and_unknown_token_are_rejected_before_redirect(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    invitation, old_token = await create_invitation_as_admin(
        oidc_context,
        organization_id=org_a,
        role_id=member_role_id,
        email="rotated@example.test",
    )
    invitation_id = invitation["id"]
    assert isinstance(old_token, str)
    assert isinstance(invitation_id, str)

    async with oidc_context.owner_session_factory() as session:
        outbox_job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert outbox_job is not None
        outbox_job.requested_at = datetime.now(UTC) - timedelta(minutes=5)
        await session.commit()
    session_response = await oidc_context.client.get("/api/v1/auth/session")
    csrf_token = session_response.json()["csrf_token"]
    resent = await oidc_context.client.post(
        f"/api/v1/organizations/{org_a}/invitations/{invitation_id}/resend",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert resent.status_code == 200
    assert "token" not in resent.json()
    assert "token" not in resent.text
    assert len(oidc_context.email_sender.messages) == 1
    assert await oidc_context.email_worker.process_next() is True
    assert len(oidc_context.email_sender.messages) == 2
    new_token = invitation_token_from_email(oidc_context.email_sender.messages[1])
    assert isinstance(new_token, str)
    assert new_token not in resent.text
    assert old_token not in resent.text
    assert new_token != old_token
    assert old_token in oidc_context.email_sender.messages[0].text_body
    assert new_token in oidc_context.email_sender.messages[1].text_body
    assert old_token not in oidc_context.email_sender.messages[1].text_body

    codes_before = set(oidc_context.provider.codes)
    async with new_client(oidc_context) as invitee_client:
        old_start = await invitee_client.post(
            "/api/v1/auth/invitation-login", json={"token": old_token}
        )
        assert old_start.status_code == 401
        assert old_start.json()["error"]["code"] == "invitation_invalid"
        unknown_start = await invitee_client.post(
            "/api/v1/auth/invitation-login",
            json={"token": "unknown-token-that-cannot-exist-123"},
        )
        assert unknown_start.status_code == 401
        assert unknown_start.json()["error"]["code"] == "invitation_invalid"
        assert "grc_oidc_tx" not in invitee_client.cookies
        current_start = await invitee_client.post(
            "/api/v1/auth/invitation-login", json={"token": new_token}
        )
        assert current_start.status_code == 200
        assert new_token not in current_start.text
        assert set_cookie_value(current_start, "grc_oidc_tx") is not None
        assert set(oidc_context.provider.codes) == codes_before


@pytest.mark.asyncio
async def test_bounce_webhook_is_secret_authenticated_without_session_csrf(
    oidc_context: OidcTestContext, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    invitation, _ = await create_invitation_as_admin(
        oidc_context,
        organization_id=org_a,
        role_id=member_role_id,
        email="oidc.bounce@example.test",
    )
    payload = {
        "organization_id": str(org_a),
        "invitation_id": str(invitation["id"]),
        "recipient": "oidc.bounce@example.test",
        "bounce_type": "hard",
        "reason_code": "mailbox_unavailable",
    }

    wrong_secret = await oidc_context.client.post(
        "/api/v1/email/bounces",
        json=payload,
        headers={"X-Bounce-Secret": "wrong-synthetic-secret"},
    )
    assert wrong_secret.status_code == 401
    assert wrong_secret.json()["error"]["code"] == "authentication_failed"

    accepted = await oidc_context.client.post(
        "/api/v1/email/bounces",
        json=payload,
        headers={
            "X-Bounce-Secret": "synthetic-bounce-secret",
            "X-Request-ID": "req-bounce-oidc-1",
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["suppressed"] is True
    assert accepted.json()["bounce_type"] == "hard"
