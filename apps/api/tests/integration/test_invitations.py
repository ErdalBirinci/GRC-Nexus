"""PostgreSQL integration tests for tenant-scoped user invitations."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.identity.invitation_email_worker import InvitationEmailWorker
from app.modules.identity.invitations import (
    hash_invitation_rate_limit_recipient,
    hash_invitation_token,
)
from app.modules.identity.models import (
    InvitationEmailOutbox,
    InvitationEmailRateLimit,
    MembershipRole,
    OrganizationInvitation,
    Permission,
    Role,
    RolePermission,
)
from tests.email_fake import RecordingEmailSender, invitation_token_from_email

pytestmark = pytest.mark.integration


def headers(subject: str, request_id: str | None = None) -> dict[str, str]:
    result = {"X-Dev-User": subject}
    if request_id:
        result["X-Request-ID"] = request_id
    return result


@pytest.fixture
async def rls_client(
    app_database_url: str, email_sender: RecordingEmailSender
) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        cors_origins="http://allowed.example",
        app_public_url="http://allowed.example",
        bounce_webhook_secret="synthetic-bounce-secret",
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        await application.state.engine.dispose()


async def _give_inviter_role(
    owner_session_factory: async_sessionmaker[AsyncSession],
    tenant_id: object,
    membership_id: object,
) -> object:
    async with owner_session_factory() as session:
        permissions = {
            permission.code: permission for permission in await session.scalars(select(Permission))
        }
        role = Role(
            tenant_id=tenant_id,
            name="Inviter",
            description="Can invite users with limited permissions.",
            scope_type="organization",
        )
        session.add(role)
        await session.flush()
        for code in ("organization.read", "user.read", "user.manage"):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role.id,
                    permission_id=permissions[code].id,
                )
            )
        session.add(
            MembershipRole(
                tenant_id=tenant_id,
                membership_id=membership_id,
                role_id=role.id,
            )
        )
        await session.commit()
        return role.id


async def _backdate_invitation_email_request(
    owner_session_factory: async_sessionmaker[AsyncSession], invitation_id: object
) -> None:
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        job.requested_at = datetime.now(UTC) - timedelta(minutes=5)
        await session.commit()


async def _backdate_rate_limit_window(
    owner_session_factory: async_sessionmaker[AsyncSession], email: str
) -> None:
    async with owner_session_factory() as session:
        rate = await session.get(
            InvitationEmailRateLimit, hash_invitation_rate_limit_recipient(email)
        )
        assert rate is not None
        rate.window_started_at = datetime.now(UTC) - timedelta(hours=2)
        await session.commit()


@pytest.mark.asyncio
async def test_invitation_lifecycle_rbac_privilege_checks_and_audit(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    globex_admin_role_id = roles[("synthetic-globex", "Organization Administrator")]
    member_id = memberships[("synthetic-acme", "dev-acme-member")]
    inviter_role_id = await _give_inviter_role(owner_session_factory, org_a, member_id)

    base = f"/api/v1/organizations/{org_a}/invitations"
    member_headers = headers("dev-acme-member")
    admin_headers = headers("dev-acme-admin")

    denied_create = await rls_client.post(
        base,
        headers=member_headers,
        json={"email": "denied@example.test", "role_id": str(auditor_role_id)},
    )
    assert denied_create.status_code == 403, denied_create.text
    assert denied_create.json()["error"]["code"] == "permission_denied"

    listing = await rls_client.get(base, headers=member_headers)
    assert listing.status_code == 200
    assert listing.json() == {"items": []}

    cross_tenant_role = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "new.person@example.test", "role_id": str(globex_admin_role_id)},
    )
    assert cross_tenant_role.status_code == 422

    escalated = await rls_client.post(
        base,
        headers=member_headers,
        json={"email": "escalated@example.test", "role_id": str(auditor_role_id)},
    )
    assert escalated.status_code == 403
    assert "cannot invite users" in escalated.json()["error"]["message"]

    created = await rls_client.post(
        base,
        headers=headers("dev-acme-admin", "req-invite-create-1"),
        json={"email": " New.Person@Example.Test ", "role_id": str(auditor_role_id)},
    )
    assert created.status_code == 201
    created_body = created.json()
    invitation_id = created_body["id"]
    assert "token" not in created_body
    assert "token" not in created.text
    assert created_body["email"] == "new.person@example.test"
    assert created_body["status"] == "pending"
    assert created_body["email_delivery"]["status"] == "queued"
    assert created_body["email_delivery"]["attempts"] == 0
    assert created_body["email_delivery"]["last_error_code"] is None
    assert created_body["email_delivery"]["next_attempt_at"] is not None
    assert created_body["email_delivery"]["sent_at"] is None
    assert created_body["role"] == {"id": str(auditor_role_id), "name": "Auditor"}
    assert created_body["invited_by_membership_id"] == str(
        memberships[("synthetic-acme", "dev-acme-admin")]
    )
    assert email_sender.messages == []
    async with owner_session_factory() as session:
        queued = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert queued is not None
        assert queued.status == "pending"
        assert queued.attempts == 0
    assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 1
    created_email = email_sender.messages[0]
    token = invitation_token_from_email(created_email)
    assert token
    assert token not in created.text
    created_link = f"http://allowed.example/invitations/accept#token={token}"
    assert created_email.recipient == "new.person@example.test"
    assert created_email.subject == "You are invited to join Synthetic Acme on GRC Nexus"
    assert created_link in created_email.text_body
    assert created_link in created_email.html_body

    async with owner_session_factory() as session:
        stored = await session.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.id == invitation_id)
        )
        assert stored is not None
        assert stored.token_hash == hash_invitation_token(token)
        assert stored.token_hash != token
        assert stored.tenant_id == org_a
        assert stored.email == "new.person@example.test"
        assert stored.role_id == auditor_role_id
        assert stored.accepted_at is None
        assert stored.revoked_at is None

    duplicate = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "NEW.PERSON@example.test", "role_id": str(auditor_role_id)},
    )
    assert duplicate.status_code == 409

    limited_create = await rls_client.post(
        base,
        headers=member_headers,
        json={"email": "allowed@example.test", "role_id": str(inviter_role_id)},
    )
    assert limited_create.status_code == 201
    allowed_id = limited_create.json()["id"]
    assert await email_worker.process_next() is True
    revoked_allowed = await rls_client.post(f"{base}/{allowed_id}/revoke", headers=member_headers)
    assert revoked_allowed.status_code == 200

    listed = await rls_client.get(base, headers=admin_headers)
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 2
    assert all("token" not in item and "token_hash" not in item for item in items)
    assert token not in listed.text
    pending_item = next(item for item in items if item["id"] == invitation_id)
    assert pending_item["status"] == "pending"
    assert pending_item["email_delivery"]["status"] == "delivered"
    assert pending_item["email_delivery"]["attempts"] == 1
    assert pending_item["email_delivery"]["last_error_code"] is None
    assert pending_item["email_delivery"]["next_attempt_at"] is None
    assert pending_item["email_delivery"]["sent_at"] is not None

    await _backdate_invitation_email_request(owner_session_factory, invitation_id)
    resend = await rls_client.post(
        f"{base}/{invitation_id}/resend",
        headers=headers("dev-acme-admin", "req-invite-resend-1"),
    )
    assert resend.status_code == 200
    resent_body = resend.json()
    assert "token" not in resent_body
    assert "token" not in resend.text
    assert resent_body["status"] == "pending"
    assert resent_body["accepted_at"] is None
    assert resent_body["email_delivery"]["status"] == "queued"
    assert resent_body["email_delivery"]["attempts"] == 0
    assert resent_body["email_delivery"]["sent_at"] is None
    assert len(email_sender.messages) == 2
    assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 3
    resent_email = email_sender.messages[2]
    assert resent_email.recipient == "new.person@example.test"
    new_token = invitation_token_from_email(resent_email)
    assert new_token not in resend.text
    assert new_token not in listed.text
    assert new_token != token
    resent_link = f"http://allowed.example/invitations/accept#token={new_token}"
    assert resent_link in resent_email.text_body
    assert resent_link in resent_email.html_body
    assert f"#token={token}" not in resent_email.text_body
    assert f"#token={token}" not in resent_email.html_body
    async with owner_session_factory() as session:
        stored_after_resend = await session.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.id == invitation_id)
        )
        assert stored_after_resend is not None
        assert stored_after_resend.token_hash == hash_invitation_token(new_token)
        assert stored_after_resend.token_hash != hash_invitation_token(token)

    revoked = await rls_client.post(
        f"{base}/{invitation_id}/revoke",
        headers=headers("dev-acme-admin", "req-invite-revoke-1"),
    )
    assert revoked.status_code == 200
    revoked_body = revoked.json()
    assert revoked_body["status"] == "revoked"
    assert revoked_body["revoked_at"] is not None
    assert revoked_body["email_delivery"]["status"] == "delivered"
    assert revoked_body["email_delivery"]["last_error_code"] is None
    assert "token" not in revoked_body
    assert token not in revoked.text
    assert new_token not in revoked.text

    second_revoke = await rls_client.post(f"{base}/{invitation_id}/revoke", headers=admin_headers)
    assert second_revoke.status_code == 409
    resend_revoked = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert resend_revoked.status_code == 409

    globex_list = await rls_client.get(
        f"/api/v1/organizations/{org_b}/invitations", headers=headers("dev-globex-admin")
    )
    assert globex_list.status_code == 200
    assert globex_list.json() == {"items": []}

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    assert audit.status_code == 200
    events = audit.json()["items"]
    actions = [event["action"] for event in events]
    assert "invitation.created" in actions
    assert "invitation.resent" in actions
    assert "invitation.revoked" in actions
    assert "invitation.email_sent" in actions
    sent_events = [
        event
        for event in events
        if event["entity_id"] == invitation_id and event["action"] == "invitation.email_sent"
    ]
    assert len(sent_events) == 2
    assert {event["safe_metadata"]["delivery"] for event in sent_events} == {
        "initial",
        "resend",
    }
    assert all(event["request_id"] is None for event in sent_events)
    assert all("email" not in event["safe_metadata"] for event in sent_events)
    assert all(
        event["actor_membership_id"] == str(memberships[("synthetic-acme", "dev-acme-admin")])
        for event in sent_events
    )
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.status_code == 200
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 2,
        "sent_total": 3,
        "resend_total": 1,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 0,
    }
    created_event = next(event for event in events if event["request_id"] == "req-invite-create-1")
    assert created_event["action"] == "invitation.created"
    assert created_event["entity_type"] == "organization_invitation"
    assert created_event["entity_id"] == invitation_id
    assert created_event["safe_metadata"] == {
        "email": "new.person@example.test",
        "role_id": str(auditor_role_id),
    }
    assert token not in str(events)
    assert new_token not in str(events)


@pytest.mark.asyncio
async def test_expired_invitation_is_audited_and_can_be_resent(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    users = phase1_data["users"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(users, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")

    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "expired.person@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    assert "token" not in created.json()
    invitation_id = created.json()["id"]
    assert email_sender.messages == []
    assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 1
    old_token = invitation_token_from_email(email_sender.messages[0])
    assert old_token not in created.text
    assert old_token in email_sender.messages[0].text_body

    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        await session.execute(
            update(OrganizationInvitation)
            .where(OrganizationInvitation.id == invitation_id)
            .values(
                created_at=now - timedelta(hours=2),
                expires_at=now - timedelta(hours=1),
            )
        )
        await session.commit()

    listing = await rls_client.get(base, headers=headers("dev-acme-auditor"))
    assert listing.status_code == 200
    item = next(entry for entry in listing.json()["items"] if entry["id"] == invitation_id)
    assert item["status"] == "expired"
    async with owner_session_factory() as session:
        expired_row = await session.get(OrganizationInvitation, invitation_id)
        assert expired_row is not None
        assert expired_row.status == "expired"
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    assert {event.action for event in events} == {
        "invitation.expired",
        "invitation.created",
        "invitation.email_sent",
    }
    expired_event = next(event for event in events if event.action == "invitation.expired")
    assert expired_event.actor_user_id == users["dev-acme-admin"]
    assert expired_event.actor_membership_id == memberships[("synthetic-acme", "dev-acme-admin")]

    expired_revoke = await rls_client.post(f"{base}/{invitation_id}/revoke", headers=admin_headers)
    assert expired_revoke.status_code == 409

    await _backdate_invitation_email_request(owner_session_factory, invitation_id)
    resent = await rls_client.post(
        f"{base}/{invitation_id}/resend",
        headers=headers("dev-acme-admin", "req-invite-resend-expired"),
    )
    assert resent.status_code == 200
    resent_body = resent.json()
    assert "token" not in resent_body
    assert "token" not in resent.text
    assert resent_body["status"] == "pending"
    assert datetime.fromisoformat(resent_body["expires_at"]) > now
    assert len(email_sender.messages) == 1
    assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 2
    new_token = invitation_token_from_email(email_sender.messages[1])
    assert new_token != old_token
    assert new_token not in resent.text
    assert new_token in email_sender.messages[1].text_body
    async with owner_session_factory() as session:
        stored = await session.get(OrganizationInvitation, invitation_id)
        assert stored is not None
        assert stored.status == "pending"
        assert stored.token_hash == hash_invitation_token(new_token)
        events = list(
            await session.scalars(
                select(AuditEvent)
                .where(AuditEvent.entity_id == invitation_id)
                .order_by(AuditEvent.occurred_at.asc())
            )
        )
    assert "invitation.expired" in {event.action for event in events}
    assert "invitation.resent" in {event.action for event in events}


@pytest.mark.asyncio
async def test_invitation_create_queues_email_and_retries_transient_delivery_failures(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")

    email_sender.transient_failures = 1
    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "retry.person@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    assert "token" not in created.text
    invitation_id = created.json()["id"]
    assert email_sender.messages == []
    async with owner_session_factory() as session:
        queued = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert queued is not None
        assert queued.status == "pending"
        assert queued.attempts == 0
        job_id = queued.id

    assert await email_worker.process_next() is True
    assert email_sender.messages == []
    retry_listing = await rls_client.get(base, headers=admin_headers)
    assert retry_listing.status_code == 200
    retry_item = next(
        entry
        for entry in retry_listing.json()["items"]
        if entry["email"] == "retry.person@example.test"
    )
    assert retry_item["email_delivery"]["status"] == "retrying"
    assert retry_item["email_delivery"]["attempts"] == 1
    assert retry_item["email_delivery"]["last_error_code"] == "transient_delivery_failed"
    assert retry_item["email_delivery"]["next_attempt_at"] is not None
    assert retry_item["email_delivery"]["sent_at"] is None
    async with owner_session_factory() as session:
        retry_events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
        retry_event = next(
            event for event in retry_events if event.action == "invitation.email_retry_scheduled"
        )
        assert retry_event.safe_metadata["error_code"] == "transient_delivery_failed"
        assert retry_event.safe_metadata["attempts"] == 1
        assert retry_event.actor_user_id is not None
        assert retry_event.actor_membership_id is not None
    retry_metrics = await rls_client.get("/api/v1/health/metrics")
    assert retry_metrics.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 0,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 1,
        "bounced_total": 0,
    }
    async with owner_session_factory() as session:
        retry_job = await session.get(InvitationEmailOutbox, job_id)
        assert retry_job is not None
        assert retry_job.status == "pending"
        assert retry_job.attempts == 1
        assert retry_job.last_error_code == "transient_delivery_failed"
        assert retry_job.locked_at is None
        assert retry_job.next_attempt_at > datetime.now(UTC)
        retry_job.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()

    assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 1
    assert email_sender.messages[0].recipient == "retry.person@example.test"
    token = invitation_token_from_email(email_sender.messages[0])
    assert token not in created.text
    async with owner_session_factory() as session:
        stored = await session.get(OrganizationInvitation, invitation_id)
        assert stored is not None
        assert stored.status == "pending"
        assert stored.token_hash == hash_invitation_token(token)
        sent_job = await session.get(InvitationEmailOutbox, job_id)
        assert sent_job is not None
        assert sent_job.status == "sent"
        assert sent_job.attempts == 2
        assert sent_job.sent_at is not None
        assert sent_job.last_error_code is None
    delivered_listing = await rls_client.get(base, headers=admin_headers)
    assert delivered_listing.status_code == 200
    delivered_item = next(
        entry
        for entry in delivered_listing.json()["items"]
        if entry["email"] == "retry.person@example.test"
    )
    assert delivered_item["email_delivery"]["status"] == "delivered"
    assert delivered_item["email_delivery"]["attempts"] == 2
    assert delivered_item["email_delivery"]["last_error_code"] is None
    assert delivered_item["email_delivery"]["next_attempt_at"] is None
    assert delivered_item["email_delivery"]["sent_at"] is not None
    async with owner_session_factory() as session:
        sent_events = list(
            await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == invitation_id,
                    AuditEvent.action == "invitation.email_sent",
                )
            )
        )
        assert len(sent_events) == 1
        assert sent_events[0].safe_metadata["attempts"] == 2
    delivered_metrics = await rls_client.get("/api/v1/health/metrics")
    assert delivered_metrics.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 1,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 1,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_permanent_delivery_failure_marks_job_failed_and_resend_requeues(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")

    email_sender.fail_delivery = True
    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "retry.person@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    assert email_sender.messages == []
    assert await email_worker.process_next() is True
    assert email_sender.messages == []

    async with owner_session_factory() as session:
        failed_job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert failed_job is not None
        assert failed_job.status == "failed"
        assert failed_job.attempts == 1
        assert failed_job.last_error_code == "permanent_delivery_failed"
        stored = await session.get(OrganizationInvitation, invitation_id)
        assert stored is not None
        assert stored.status == "pending"

    listed = await rls_client.get(base, headers=admin_headers)
    assert listed.status_code == 200
    item = next(
        entry for entry in listed.json()["items"] if entry["email"] == "retry.person@example.test"
    )
    assert item["status"] == "pending"
    assert item["email_delivery"]["status"] == "failed"
    assert item["email_delivery"]["attempts"] == 1
    assert item["email_delivery"]["last_error_code"] == "permanent_delivery_failed"
    assert item["email_delivery"]["next_attempt_at"] is None
    assert item["email_delivery"]["sent_at"] is None
    assert "token" not in item
    async with owner_session_factory() as session:
        failed_events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
        failed_event = next(
            event for event in failed_events if event.action == "invitation.email_failed"
        )
        assert failed_event.safe_metadata["error_code"] == "permanent_delivery_failed"
        assert failed_event.safe_metadata["attempts"] == 1
    failed_metrics = await rls_client.get("/api/v1/health/metrics")
    assert failed_metrics.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 0,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 1,
        "retry_total": 0,
        "bounced_total": 0,
    }

    email_sender.fail_delivery = False
    await _backdate_invitation_email_request(owner_session_factory, invitation_id)
    resent = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert resent.status_code == 200
    resent_body = resent.json()
    assert "token" not in resent_body
    assert "token" not in resent.text
    assert resent_body["email_delivery"]["status"] == "queued"
    assert email_sender.messages == []
    assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 1
    assert email_sender.messages[0].recipient == "retry.person@example.test"
    resent_token = invitation_token_from_email(email_sender.messages[0])
    assert resent_token not in resent.text
    async with owner_session_factory() as session:
        stored_after_resend = await session.get(OrganizationInvitation, invitation_id)
        assert stored_after_resend is not None
        assert stored_after_resend.token_hash == hash_invitation_token(resent_token)
        requeued_job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert requeued_job is not None
        assert requeued_job.status == "sent"
        assert requeued_job.attempts == 1
        assert requeued_job.generation == 2
        recovered_events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    resent_sent_event = next(
        event
        for event in recovered_events
        if event.action == "invitation.email_sent" and event.safe_metadata["delivery"] == "resend"
    )
    assert resent_sent_event.safe_metadata["generation"] == 2
    final_metrics = await rls_client.get("/api/v1/health/metrics")
    assert final_metrics.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 1,
        "resend_total": 1,
        "cancelled_total": 0,
        "failed_total": 1,
        "retry_total": 0,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_worker_processes_cross_tenant_jobs_and_cancels_revoked_invitations(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    acme_role_id = roles[("synthetic-acme", "Member")]
    globex_role_id = roles[("synthetic-globex", "Member")]

    base_a = f"/api/v1/organizations/{org_a}/invitations"
    base_b = f"/api/v1/organizations/{org_b}/invitations"
    created_a = await rls_client.post(
        base_a,
        headers=headers("dev-acme-admin"),
        json={"email": "acme.queued@example.test", "role_id": str(acme_role_id)},
    )
    assert created_a.status_code == 201
    created_b = await rls_client.post(
        base_b,
        headers=headers("dev-globex-admin"),
        json={"email": "globex.revoked@example.test", "role_id": str(globex_role_id)},
    )
    assert created_b.status_code == 201
    globex_id = created_b.json()["id"]
    revoked = await rls_client.post(
        f"{base_b}/{globex_id}/revoke", headers=headers("dev-globex-admin")
    )
    assert revoked.status_code == 200
    assert revoked.json()["email_delivery"]["status"] == "cancelled"
    assert revoked.json()["email_delivery"]["last_error_code"] == "invitation_revoked"
    cancelled_metrics = await rls_client.get("/api/v1/health/metrics")
    assert cancelled_metrics.json()["invitation_email"]["cancelled_total"] == 1
    globex_audit = await rls_client.get(
        f"/api/v1/organizations/{org_b}/audit-events", headers=headers("dev-globex-admin")
    )
    assert globex_audit.status_code == 200
    cancelled_event = next(
        event
        for event in globex_audit.json()["items"]
        if event["action"] == "invitation.email_cancelled"
    )
    assert cancelled_event["entity_id"] == globex_id
    assert cancelled_event["safe_metadata"] == {
        "role_id": str(globex_role_id),
        "reason": "invitation_revoked",
        "generation": 1,
    }

    assert await email_worker.process_next() is True
    assert [message.recipient for message in email_sender.messages] == ["acme.queued@example.test"]
    assert await email_worker.process_next() is False
    async with owner_session_factory() as session:
        revoked_job = await session.scalar(
            select(InvitationEmailOutbox).where(InvitationEmailOutbox.invitation_id == globex_id)
        )
        assert revoked_job is not None
        assert revoked_job.status == "cancelled"
        assert revoked_job.last_error_code == "invitation_revoked"

    created_b2 = await rls_client.post(
        base_b,
        headers=headers("dev-globex-admin"),
        json={"email": "globex.queued@example.test", "role_id": str(globex_role_id)},
    )
    assert created_b2.status_code == 201
    assert await email_worker.process_next() is True
    assert [message.recipient for message in email_sender.messages] == [
        "acme.queued@example.test",
        "globex.queued@example.test",
    ]
    cross_tenant_metrics = await rls_client.get("/api/v1/health/metrics")
    assert cross_tenant_metrics.json()["invitation_email"] == {
        "send_total": 3,
        "sent_total": 2,
        "resend_total": 0,
        "cancelled_total": 1,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_worker_recovers_stale_processing_lease(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    created = await rls_client.post(
        f"/api/v1/organizations/{org_a}/invitations",
        headers=headers("dev-acme-admin"),
        json={"email": "stale.lease@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        job.status = "processing"
        job.locked_at = now - timedelta(minutes=5)
        job.attempts = 1
        await session.commit()

    assert await email_worker.process_next(now=now) is True
    assert len(email_sender.messages) == 1
    assert email_sender.messages[0].recipient == "stale.lease@example.test"
    async with owner_session_factory() as session:
        recovered = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert recovered is not None
        assert recovered.status == "sent"
        assert recovered.attempts == 2
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    retry_event = next(
        event for event in events if event.action == "invitation.email_retry_scheduled"
    )
    assert retry_event.safe_metadata["error_code"] == "delivery_lease_expired"
    sent_event = next(event for event in events if event.action == "invitation.email_sent")
    assert sent_event.safe_metadata["attempts"] == 2
    stale_metrics = await rls_client.get("/api/v1/health/metrics")
    assert stale_metrics.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 1,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 1,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_resend_cooldown_returns_429_with_retry_after(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")

    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "cooldown@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    async with owner_session_factory() as session:
        original = await session.get(OrganizationInvitation, invitation_id)
        assert original is not None
        original_hash = original.token_hash

    blocked = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert blocked.status_code == 429
    assert "token" not in blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "invitation_resend_cooldown"
    assert "Try again in" in error["message"]
    retry_after = int(blocked.headers["retry-after"])
    assert 1 <= retry_after <= 60
    async with owner_session_factory() as session:
        unchanged = await session.get(OrganizationInvitation, invitation_id)
        assert unchanged is not None
        assert unchanged.token_hash == original_hash
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.generation == 1
        assert job.status == "pending"

    await _backdate_invitation_email_request(owner_session_factory, invitation_id)
    allowed = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert allowed.status_code == 200
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.generation == 2
    immediate_again = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert immediate_again.status_code == 429
    assert immediate_again.json()["error"]["code"] == "invitation_resend_cooldown"
    assert int(immediate_again.headers["retry-after"]) >= 1


@pytest.mark.asyncio
async def test_invitation_email_rate_limit_is_shared_by_create_and_resend(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    member_role_a = roles[("synthetic-acme", "Member")]
    member_role_b = roles[("synthetic-globex", "Member")]
    base_a = f"/api/v1/organizations/{org_a}/invitations"
    base_b = f"/api/v1/organizations/{org_b}/invitations"
    target_email = "spam.target@example.test"

    for index in range(5):
        if index % 2 == 0:
            base, admin_headers, role_id = base_a, headers("dev-acme-admin"), member_role_a
        else:
            base, admin_headers, role_id = base_b, headers("dev-globex-admin"), member_role_b
        created = await rls_client.post(
            base,
            headers=admin_headers,
            json={"email": target_email, "role_id": str(role_id)},
        )
        assert created.status_code == 201, created.text
        invitation_id = created.json()["id"]
        revoked = await rls_client.post(f"{base}/{invitation_id}/revoke", headers=admin_headers)
        assert revoked.status_code == 200

    blocked = await rls_client.post(
        base_a,
        headers=headers("dev-acme-admin"),
        json={"email": target_email, "role_id": str(member_role_a)},
    )
    assert blocked.status_code == 429
    assert "token" not in blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "invitation_rate_limited"
    assert "Too many invitation emails" in error["message"]
    retry_after = int(blocked.headers["retry-after"])
    assert 1 <= retry_after <= 3600

    await _backdate_rate_limit_window(owner_session_factory, target_email)
    created = await rls_client.post(
        base_a,
        headers=headers("dev-acme-admin"),
        json={"email": target_email, "role_id": str(member_role_a)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    for _ in range(4):
        await _backdate_invitation_email_request(owner_session_factory, invitation_id)
        resent = await rls_client.post(
            f"{base_a}/{invitation_id}/resend", headers=headers("dev-acme-admin")
        )
        assert resent.status_code == 200, resent.text

    await _backdate_invitation_email_request(owner_session_factory, invitation_id)
    resend_blocked = await rls_client.post(
        f"{base_a}/{invitation_id}/resend", headers=headers("dev-acme-admin")
    )
    assert resend_blocked.status_code == 429
    assert resend_blocked.json()["error"]["code"] == "invitation_rate_limited"
    assert 1 <= int(resend_blocked.headers["retry-after"]) <= 3600
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.generation == 5


@pytest.mark.asyncio
async def test_worker_cancels_email_for_expired_invitation_and_audits(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    created = await rls_client.post(
        f"/api/v1/organizations/{org_a}/invitations",
        headers=headers("dev-acme-admin"),
        json={"email": "worker.expired@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        await session.execute(
            update(OrganizationInvitation)
            .where(OrganizationInvitation.id == invitation_id)
            .values(
                created_at=now - timedelta(hours=2),
                expires_at=now - timedelta(hours=1),
            )
        )
        await session.commit()

    assert await email_worker.process_next() is True
    assert email_sender.messages == []
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.status == "cancelled"
        assert job.last_error_code == "invitation_expired"
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    cancelled_event = next(
        event for event in events if event.action == "invitation.email_cancelled"
    )
    assert cancelled_event.safe_metadata == {
        "role_id": str(member_role_id),
        "reason": "invitation_expired",
        "generation": 1,
        "attempts": 1,
    }
    assert cancelled_event.actor_user_id is not None
    assert "invitation.email_sent" not in {event.action for event in events}
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 0,
        "resend_total": 0,
        "cancelled_total": 1,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_transient_delivery_exhaustion_marks_failed_and_audits(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    created = await rls_client.post(
        f"/api/v1/organizations/{org_a}/invitations",
        headers=headers("dev-acme-admin"),
        json={"email": "exhausted@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    email_sender.transient_failures = 10
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        job.attempts = 5
        await session.commit()

    assert await email_worker.process_next() is True
    assert email_sender.messages == []
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.status == "failed"
        assert job.attempts == 6
        assert job.last_error_code == "transient_delivery_exhausted"
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    failed_event = next(event for event in events if event.action == "invitation.email_failed")
    assert failed_event.safe_metadata["error_code"] == "transient_delivery_exhausted"
    assert failed_event.safe_metadata["attempts"] == 6
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 0,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 1,
        "retry_total": 0,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_rate_limited_resend_does_not_commit_expiry_or_metrics(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    email = "rollback.expired@example.test"
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")

    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": email, "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        invitation = await session.get(OrganizationInvitation, invitation_id)
        assert invitation is not None
        original_hash = invitation.token_hash
        invitation.created_at = now - timedelta(hours=2)
        invitation.expires_at = now - timedelta(hours=1)
        rate = await session.get(
            InvitationEmailRateLimit, hash_invitation_rate_limit_recipient(email)
        )
        assert rate is not None
        rate.send_count = 5
        await session.commit()
    await _backdate_invitation_email_request(owner_session_factory, invitation_id)

    blocked = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "invitation_rate_limited"
    async with owner_session_factory() as session:
        unchanged = await session.get(OrganizationInvitation, invitation_id)
        assert unchanged is not None
        assert unchanged.status == "pending"
        assert unchanged.token_hash == original_hash
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.status == "pending"
        assert job.generation == 1
        actions = set(
            await session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.entity_type == "organization_invitation",
                    AuditEvent.entity_id == invitation_id,
                )
            )
        )
        assert actions == {"invitation.created"}
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 0,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_worker_fails_stale_processing_lease_at_max_attempts(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    created = await rls_client.post(
        f"/api/v1/organizations/{org_a}/invitations",
        headers=headers("dev-acme-admin"),
        json={"email": "stale.failed@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        job.status = "processing"
        job.locked_at = now - timedelta(minutes=5)
        job.attempts = 5
        await session.commit()

    assert await email_worker.process_next(now=now) is False
    assert email_sender.messages == []
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.status == "failed"
        assert job.locked_at is None
        assert job.attempts == 5
        assert job.last_error_code == "delivery_lease_expired"
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    failed_event = next(event for event in events if event.action == "invitation.email_failed")
    assert failed_event.safe_metadata["error_code"] == "delivery_lease_expired"
    assert failed_event.safe_metadata["attempts"] == 5
    assert "email" not in failed_event.safe_metadata
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 0,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 1,
        "retry_total": 0,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_worker_cancels_email_when_invitation_is_not_pending(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    created = await rls_client.post(
        f"/api/v1/organizations/{org_a}/invitations",
        headers=headers("dev-acme-admin"),
        json={"email": "accepted.early@example.test", "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        await session.execute(
            update(OrganizationInvitation)
            .where(OrganizationInvitation.id == invitation_id)
            .values(status="accepted", accepted_at=now)
        )
        await session.commit()

    assert await email_worker.process_next() is True
    assert email_sender.messages == []
    async with owner_session_factory() as session:
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.status == "cancelled"
        assert job.attempts == 1
        assert job.last_error_code == "invitation_unavailable"
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )
    cancelled_event = next(
        event for event in events if event.action == "invitation.email_cancelled"
    )
    assert cancelled_event.safe_metadata == {
        "role_id": str(member_role_id),
        "generation": 1,
        "reason": "invitation_unavailable",
        "attempts": 1,
    }
    assert "invitation.email_sent" not in {event.action for event in events}
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 0,
        "resend_total": 0,
        "cancelled_total": 1,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 0,
    }


@pytest.mark.asyncio
async def test_bounce_webhook_records_hard_bounce_audits_lists_and_blocks_email(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    admin_membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")
    webhook = "/api/v1/email/bounces"

    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "Bounce.Target@Example.Test", "role_id": str(auditor_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 1
    delivered = email_sender.messages[0]
    assert delivered.headers == (
        ("X-GRC-Organization-ID", str(org_a)),
        ("X-GRC-Invitation-ID", invitation_id),
    )

    payload = {
        "organization_id": str(org_a),
        "invitation_id": invitation_id,
        "recipient": " Bounce.Target@Example.Test ",
        "bounce_type": "hard",
        "reason_code": " Mailbox_Unavailable ",
    }
    missing_secret = await rls_client.post(webhook, json=payload)
    assert missing_secret.status_code == 401
    assert missing_secret.json()["error"]["code"] == "authentication_failed"
    wrong_secret = await rls_client.post(
        webhook, json=payload, headers={"X-Bounce-Secret": "wrong-synthetic-secret"}
    )
    assert wrong_secret.status_code == 401
    assert wrong_secret.json()["error"]["code"] == "authentication_failed"

    wrong_tenant = await rls_client.post(
        webhook,
        headers={"X-Bounce-Secret": "synthetic-bounce-secret"},
        json={**payload, "organization_id": str(org_b)},
    )
    assert wrong_tenant.status_code == 404
    assert wrong_tenant.json()["error"]["code"] == "not_found"
    wrong_recipient = await rls_client.post(
        webhook,
        headers={"X-Bounce-Secret": "synthetic-bounce-secret"},
        json={**payload, "recipient": "someone.else@example.test"},
    )
    assert wrong_recipient.status_code == 422
    assert wrong_recipient.json()["error"]["code"] == "validation_error"
    invalid_reason = await rls_client.post(
        webhook,
        headers={"X-Bounce-Secret": "synthetic-bounce-secret"},
        json={**payload, "reason_code": "Bad reason!"},
    )
    assert invalid_reason.status_code == 422
    assert invalid_reason.json()["error"]["code"] == "validation_error"

    bounced = await rls_client.post(
        webhook,
        headers={
            "X-Bounce-Secret": "synthetic-bounce-secret",
            "X-Request-ID": "req-bounce-hard-1",
        },
        json=payload,
    )
    assert bounced.status_code == 200, bounced.text
    bounce_body = bounced.json()
    assert bounce_body["email"] == "bounce.target@example.test"
    assert bounce_body["bounce_type"] == "hard"
    assert bounce_body["suppressed"] is True
    assert bounce_body["reason_code"] == "mailbox_unavailable"
    assert bounce_body["bounce_count"] == 1
    assert bounce_body["first_bounced_at"]
    assert bounce_body["last_bounced_at"]

    listed = await rls_client.get(
        f"/api/v1/organizations/{org_a}/failed-email-addresses", headers=admin_headers
    )
    assert listed.status_code == 200
    assert listed.json() == {"items": [bounce_body]}
    globex_listed = await rls_client.get(
        f"/api/v1/organizations/{org_b}/failed-email-addresses",
        headers=headers("dev-globex-admin"),
    )
    assert globex_listed.status_code == 200
    assert globex_listed.json() == {"items": []}

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    assert audit.status_code == 200
    events = audit.json()["items"]
    bounce_event = next(event for event in events if event["request_id"] == "req-bounce-hard-1")
    assert bounce_event["action"] == "invitation.email_bounced"
    assert bounce_event["entity_type"] == "organization_invitation"
    assert bounce_event["entity_id"] == invitation_id
    assert bounce_event["actor_membership_id"] == str(admin_membership_id)
    assert bounce_event["safe_metadata"] == {
        "role_id": str(auditor_role_id),
        "bounce_type": "hard",
        "reason_code": "mailbox_unavailable",
        "bounce_count": 1,
        "suppressed": True,
    }
    assert "bounce.target@example.test" not in str(bounce_event)

    async with owner_session_factory() as session:
        before_invitation = await session.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.id == invitation_id)
        )
        before_job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert before_invitation is not None
        assert before_job is not None
        token_hash_before = before_invitation.token_hash
        generation_before = before_job.generation
        attempts_before = before_job.attempts

    blocked_resend = await rls_client.post(
        f"{base}/{invitation_id}/resend",
        headers=headers("dev-acme-admin", "req-bounce-resend-blocked"),
    )
    assert blocked_resend.status_code == 409
    assert blocked_resend.json()["error"]["code"] == "email_address_suppressed"
    blocked_create = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": "BOUNCE.TARGET@example.test", "role_id": str(auditor_role_id)},
    )
    assert blocked_create.status_code == 409
    assert blocked_create.json()["error"]["code"] == "email_address_suppressed"
    assert len(email_sender.messages) == 1

    async with owner_session_factory() as session:
        after_invitation = await session.scalar(
            select(OrganizationInvitation).where(OrganizationInvitation.id == invitation_id)
        )
        after_job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert after_invitation is not None
        assert after_job is not None
        assert after_invitation.token_hash == token_hash_before
        assert after_job.generation == generation_before
        assert after_job.status == "sent"
        assert after_job.attempts == attempts_before

    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.status_code == 200
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 1,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 1,
    }


@pytest.mark.asyncio
async def test_soft_and_repeat_bounces_preserve_hard_suppression_and_list_newest_first(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    admin_membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")
    webhook = "/api/v1/email/bounces"
    secret_headers = {"X-Bounce-Secret": "synthetic-bounce-secret"}

    invitations: dict[str, str] = {}
    for email in ("soft.target@example.test", "other.bounce@example.test"):
        response = await rls_client.post(
            base,
            headers=admin_headers,
            json={"email": email, "role_id": str(auditor_role_id)},
        )
        assert response.status_code == 201
        invitations[email] = response.json()["id"]
        assert await email_worker.process_next() is True
    assert len(email_sender.messages) == 2

    async def post_bounce(
        email: str,
        bounce_type: str,
        reason_code: str,
        request_id: str,
    ) -> dict[str, object]:
        response = await rls_client.post(
            webhook,
            headers={**secret_headers, "X-Request-ID": request_id},
            json={
                "organization_id": str(org_a),
                "invitation_id": invitations[email],
                "recipient": email,
                "bounce_type": bounce_type,
                "reason_code": reason_code,
            },
        )
        assert response.status_code == 200, response.text
        return response.json()

    soft_first = await post_bounce("soft.target@example.test", "soft", "mailbox_full", "req-soft-1")
    assert soft_first["bounce_type"] == "soft"
    assert soft_first["suppressed"] is False
    assert soft_first["reason_code"] == "mailbox_full"
    assert soft_first["bounce_count"] == 1
    first_bounced_at = soft_first["first_bounced_at"]
    soft_second = await post_bounce(
        "soft.target@example.test", "soft", "message_expired", "req-soft-2"
    )
    assert soft_second["bounce_count"] == 2
    assert soft_second["bounce_type"] == "soft"
    assert soft_second["suppressed"] is False
    assert soft_second["reason_code"] == "message_expired"
    assert soft_second["first_bounced_at"] == first_bounced_at
    hard = await post_bounce(
        "soft.target@example.test", "hard", "mailbox_unavailable", "req-soft-3"
    )
    assert hard["bounce_count"] == 3
    assert hard["bounce_type"] == "hard"
    assert hard["suppressed"] is True
    assert hard["reason_code"] == "mailbox_unavailable"
    assert hard["first_bounced_at"] == first_bounced_at
    soft_after_hard = await post_bounce(
        "soft.target@example.test", "soft", "mailbox_full", "req-soft-4"
    )
    assert soft_after_hard["bounce_count"] == 4
    assert soft_after_hard["bounce_type"] == "hard"
    assert soft_after_hard["suppressed"] is True
    assert soft_after_hard["reason_code"] == "mailbox_unavailable"
    assert soft_after_hard["first_bounced_at"] == first_bounced_at
    other = await post_bounce(
        "other.bounce@example.test", "soft", "temporary_failure", "req-soft-other"
    )
    assert other["email"] == "other.bounce@example.test"
    assert other["suppressed"] is False

    listed = await rls_client.get(
        f"/api/v1/organizations/{org_a}/failed-email-addresses", headers=admin_headers
    )
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert [item["email"] for item in items] == [
        "other.bounce@example.test",
        "soft.target@example.test",
    ]
    assert items[0]["bounce_type"] == "soft"
    assert items[1]["bounce_type"] == "hard"
    assert items[1]["bounce_count"] == 4
    assert items[1]["suppressed"] is True

    async with owner_session_factory() as session:
        bounce_events = list(
            await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "invitation.email_bounced",
                    AuditEvent.entity_id == uuid.UUID(invitations["soft.target@example.test"]),
                )
            )
        )
    sorted_events = sorted(
        bounce_events, key=lambda event: int(event.safe_metadata["bounce_count"])
    )
    assert [event.safe_metadata["bounce_count"] for event in sorted_events] == [1, 2, 3, 4]
    assert [event.safe_metadata["bounce_type"] for event in sorted_events] == [
        "soft",
        "soft",
        "hard",
        "hard",
    ]
    assert [event.safe_metadata["suppressed"] for event in sorted_events] == [
        False,
        False,
        True,
        True,
    ]
    assert sorted_events[-1].safe_metadata["reason_code"] == "mailbox_unavailable"
    assert all(
        event.safe_metadata["role_id"] == str(auditor_role_id)
        and event.actor_membership_id == admin_membership_id
        and "email" not in event.safe_metadata
        for event in bounce_events
    )

    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.status_code == 200
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 2,
        "sent_total": 2,
        "resend_total": 0,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 5,
    }


@pytest.mark.asyncio
async def test_worker_cancels_queued_email_for_suppressed_address(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    member_role_id = roles[("synthetic-acme", "Member")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")
    email = "suppressed.worker@example.test"

    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": email, "role_id": str(member_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    assert await email_worker.process_next() is True
    assert [message.recipient for message in email_sender.messages] == [email]

    bounce = await rls_client.post(
        "/api/v1/email/bounces",
        headers={"X-Bounce-Secret": "synthetic-bounce-secret"},
        json={
            "organization_id": str(org_a),
            "invitation_id": invitation_id,
            "recipient": email,
            "bounce_type": "hard",
            "reason_code": "mailbox_unavailable",
        },
    )
    assert bounce.status_code == 200, bounce.text
    assert bounce.json()["suppressed"] is True

    now = datetime.now(UTC)
    async with owner_session_factory() as session:
        invitation = await session.get(OrganizationInvitation, invitation_id)
        assert invitation is not None
        token_hash_before = invitation.token_hash
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        job.status = "pending"
        job.generation = 2
        job.attempts = 0
        job.locked_at = None
        job.sent_at = None
        job.next_attempt_at = now
        await session.commit()

    assert await email_worker.process_next(now=now) is True
    assert [message.recipient for message in email_sender.messages] == [email]
    assert await email_worker.process_next(now=now) is False

    async with owner_session_factory() as session:
        invitation = await session.get(OrganizationInvitation, invitation_id)
        assert invitation is not None
        assert invitation.token_hash == token_hash_before
        job = await session.scalar(
            select(InvitationEmailOutbox).where(
                InvitationEmailOutbox.invitation_id == invitation_id
            )
        )
        assert job is not None
        assert job.status == "cancelled"
        assert job.last_error_code == "email_address_suppressed"
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation_id))
        )

    cancelled = next(event for event in events if event.action == "invitation.email_cancelled")
    assert cancelled.safe_metadata == {
        "role_id": str(member_role_id),
        "reason": "email_address_suppressed",
        "generation": 2,
        "attempts": 1,
    }
    assert email not in str(cancelled.safe_metadata)
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.status_code == 200
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 1,
        "resend_total": 0,
        "cancelled_total": 1,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 1,
    }


@pytest.mark.asyncio
async def test_clear_email_suppression_restores_email_and_audits(
    rls_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    users = phase1_data["users"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    assert isinstance(users, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    admin_membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    base = f"/api/v1/organizations/{org_a}/invitations"
    admin_headers = headers("dev-acme-admin")
    email = "clear.suppressed@example.test"

    created = await rls_client.post(
        base,
        headers=admin_headers,
        json={"email": email, "role_id": str(auditor_role_id)},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]
    assert await email_worker.process_next() is True
    assert [message.recipient for message in email_sender.messages] == [email]

    bounced = await rls_client.post(
        "/api/v1/email/bounces",
        headers={"X-Bounce-Secret": "synthetic-bounce-secret"},
        json={
            "organization_id": str(org_a),
            "invitation_id": invitation_id,
            "recipient": email,
            "bounce_type": "hard",
            "reason_code": "mailbox_unavailable",
        },
    )
    assert bounced.status_code == 200, bounced.text
    failed_id = bounced.json()["id"]
    failed_base = f"/api/v1/organizations/{org_a}/failed-email-addresses"
    clear_url = f"{failed_base}/{failed_id}/clear-suppression"

    blocked_resend = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert blocked_resend.status_code == 409
    assert blocked_resend.json()["error"]["code"] == "email_address_suppressed"

    denied = await rls_client.post(clear_url, headers=headers("dev-acme-member"))
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"

    cross_tenant = await rls_client.post(
        f"/api/v1/organizations/{org_b}/failed-email-addresses/{failed_id}/clear-suppression",
        headers=headers("dev-globex-admin"),
    )
    assert cross_tenant.status_code == 404

    cleared = await rls_client.post(
        clear_url, headers=headers("dev-acme-admin", "req-clear-suppression-1")
    )
    assert cleared.status_code == 200, cleared.text
    cleared_body = cleared.json()
    assert cleared_body["suppressed"] is False
    assert cleared_body["suppression_cleared_at"] is not None
    assert cleared_body["suppression_cleared_by_display_name"] == ("Acme Synthetic Administrator")
    assert {
        key: value
        for key, value in cleared_body.items()
        if key
        not in {"suppressed", "suppression_cleared_at", "suppression_cleared_by_display_name"}
    } == {
        key: value
        for key, value in bounced.json().items()
        if key
        not in {
            "suppressed",
            "suppression_cleared_at",
            "suppression_cleared_by_display_name",
        }
    }

    repeat = await rls_client.post(clear_url, headers=admin_headers)
    assert repeat.status_code == 409
    assert repeat.json()["error"]["code"] == "conflict"

    listed = await rls_client.get(failed_base, headers=admin_headers)
    assert listed.status_code == 200
    assert listed.json() == {"items": [cleared_body]}

    async with owner_session_factory() as session:
        events = list(
            await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "invitation.email_suppression_cleared"
                )
            )
        )
    assert len(events) == 1
    event = events[0]
    assert event.tenant_id == org_a
    assert event.entity_type == "failed_email_address"
    assert event.entity_id == uuid.UUID(failed_id)
    assert event.actor_user_id == users["dev-acme-admin"]
    assert event.actor_membership_id == admin_membership_id
    assert event.request_id == "req-clear-suppression-1"
    assert event.safe_metadata == {
        "bounce_type": "hard",
        "reason_code": "mailbox_unavailable",
        "bounce_count": 1,
    }
    assert email not in str(event.safe_metadata)

    await _backdate_invitation_email_request(owner_session_factory, invitation_id)
    resent = await rls_client.post(f"{base}/{invitation_id}/resend", headers=admin_headers)
    assert resent.status_code == 200, resent.text
    assert await email_worker.process_next() is True
    assert [message.recipient for message in email_sender.messages] == [email, email]
    metrics_response = await rls_client.get("/api/v1/health/metrics")
    assert metrics_response.status_code == 200
    assert metrics_response.json()["invitation_email"] == {
        "send_total": 1,
        "sent_total": 2,
        "resend_total": 1,
        "cancelled_total": 0,
        "failed_total": 0,
        "retry_total": 0,
        "bounced_total": 1,
    }
