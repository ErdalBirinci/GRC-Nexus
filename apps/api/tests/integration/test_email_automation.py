"""PostgreSQL integration tests for automatic bounce, reminders and retention."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app
from app.modules.identity.bounce_ingestion import BounceIngestionWorker
from app.modules.identity.invitation_email_worker import InvitationEmailWorker
from app.modules.identity.models import (
    FailedEmailAddress,
    InvitationEmailReminder,
    OrganizationInvitation,
)
from tests.email_fake import RecordingEmailSender, invitation_token_from_email
from tests.test_bounce_dsn import make_dsn

pytestmark = pytest.mark.integration

SIGNING_SECRET = "synthetic-bounce-signing-secret-0001"


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


def signed_headers(body: bytes, *, timestamp: int | None = None) -> dict[str, str]:
    stamp = int(time.time()) if timestamp is None else timestamp
    signature = hmac.new(
        SIGNING_SECRET.encode("utf-8"),
        f"{stamp}.".encode() + body,
        hashlib.sha256,
    ).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Bounce-Timestamp": str(stamp),
        "X-Bounce-Signature": f"sha256={signature}",
    }


@pytest.fixture
async def automation_client(
    app_database_url: str, email_sender: RecordingEmailSender
) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        cors_origins="http://allowed.example",
        app_public_url="http://allowed.example",
        bounce_webhook_signing_secret=SIGNING_SECRET,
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


async def _create_and_send_invitation(
    client: httpx.AsyncClient,
    email_worker: InvitationEmailWorker,
    *,
    org_a: object,
    role_id: object,
    email: str,
) -> str:
    created = await client.post(
        f"/api/v1/organizations/{org_a}/invitations",
        headers=headers("dev-acme-admin"),
        json={"email": email, "role_id": str(role_id)},
    )
    assert created.status_code == 201, created.text
    assert await email_worker.process_next() is True
    return str(created.json()["id"])


class FakeBounceInbox:
    def __init__(self, messages: list[tuple[str, bytes]]) -> None:
        self._messages = messages
        self.seen: set[str] = set()

    async def fetch_unseen(self) -> list[tuple[str, bytes]]:
        return [(uid, raw) for uid, raw in self._messages if uid not in self.seen]

    async def mark_seen(self, uid: str) -> None:
        self.seen.add(uid)

    async def aclose(self) -> None:
        return None


@pytest.mark.asyncio
async def test_signed_bounce_webhook_deduplicates_reports_and_rejects_bad_signatures(
    automation_client: httpx.AsyncClient,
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
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    email = "signed.bounce@example.test"
    invitation_id = await _create_and_send_invitation(
        automation_client,
        email_worker,
        org_a=org_a,
        role_id=auditor_role_id,
        email=email,
    )
    assert len(email_sender.messages) == 1

    payload = {
        "organization_id": str(org_a),
        "invitation_id": invitation_id,
        "recipient": email,
        "bounce_type": "hard",
        "reason_code": "mailbox_unavailable",
        "event_id": "provider-event-001",
    }
    body = json.dumps(payload, separators=(",", ":")).encode()
    unauth = await automation_client.post("/api/v1/email/bounces", content=body, headers={})
    assert unauth.status_code == 401
    bad = await automation_client.post(
        "/api/v1/email/bounces",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Bounce-Timestamp": str(int(time.time())),
            "X-Bounce-Signature": "sha256=" + "0" * 64,
        },
    )
    assert bad.status_code == 401
    expired = await automation_client.post(
        "/api/v1/email/bounces",
        content=body,
        headers=signed_headers(body, timestamp=int(time.time()) - 3600),
    )
    assert expired.status_code == 401

    accepted = await automation_client.post(
        "/api/v1/email/bounces", content=body, headers=signed_headers(body)
    )
    assert accepted.status_code == 200, accepted.text
    failed_id = accepted.json()["id"]
    duplicate = await automation_client.post(
        "/api/v1/email/bounces", content=body, headers=signed_headers(body)
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == failed_id
    assert duplicate.json()["bounce_count"] == 1

    conflicting_body = json.dumps(
        {**payload, "bounce_type": "soft"}, separators=(",", ":")
    ).encode()
    conflict = await automation_client.post(
        "/api/v1/email/bounces",
        content=conflicting_body,
        headers=signed_headers(conflicting_body),
    )
    assert conflict.status_code == 409

    async with owner_session_factory() as session:
        failed = await session.scalar(
            select(FailedEmailAddress).where(FailedEmailAddress.email == email)
        )
        assert failed is not None
        assert failed.bounce_count == 1
        assert failed.suppressed is True
        bounced_events = await session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.entity_id == uuid.UUID(invitation_id),
                AuditEvent.action == "invitation.email_bounced",
            )
        )
        assert bounced_events == 1
    metrics = await automation_client.get("/api/v1/health/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["invitation_email"]["bounced_total"] == 1


@pytest.mark.asyncio
async def test_dsn_inbox_worker_ingests_and_deduplicates_bounce_messages(
    automation_client: httpx.AsyncClient,
    email_sender: RecordingEmailSender,
    email_worker: InvitationEmailWorker,
    app_database_url: str,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    roles = phase1_data["roles"]
    assert isinstance(organizations, dict)
    assert isinstance(roles, dict)
    org_a = organizations["synthetic-acme"]
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    email = "dsn.bounce@example.test"
    invitation_id = await _create_and_send_invitation(
        automation_client,
        email_worker,
        org_a=org_a,
        role_id=auditor_role_id,
        email=email,
    )
    raw = make_dsn(
        organization_id=str(org_a),
        invitation_id=invitation_id,
        recipient=email,
        message_id="<dsn-bounce-integration@example.test>",
    )
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=app_database_url,
        log_level="WARNING",
    )
    engine = create_engine(settings)
    inbox = FakeBounceInbox([("uid-1", raw)])
    ingestion = BounceIngestionWorker(create_session_factory(engine), inbox, settings)
    try:
        assert await ingestion.poll_once() == 1
        assert "uid-1" in inbox.seen
        redelivery = FakeBounceInbox([("uid-2", raw)])
        second_worker = BounceIngestionWorker(create_session_factory(engine), redelivery, settings)
        await second_worker.poll_once()
        assert "uid-2" in redelivery.seen
    finally:
        await engine.dispose()

    async with owner_session_factory() as session:
        failed = await session.scalar(
            select(FailedEmailAddress).where(FailedEmailAddress.email == email)
        )
        assert failed is not None
        assert failed.suppressed is True
        assert failed.bounce_count == 1
        assert failed.reason_code == "mailbox_unavailable"
        bounced_events = await session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.entity_id == uuid.UUID(invitation_id),
                AuditEvent.action == "invitation.email_bounced",
            )
        )
        assert bounced_events == 1


@pytest.mark.asyncio
async def test_worker_sends_one_reminder_before_expiry_without_extending_expiry(
    automation_client: httpx.AsyncClient,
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
    auditor_role_id = roles[("synthetic-acme", "Auditor")]
    email = "reminder.person@example.test"
    invitation_id = await _create_and_send_invitation(
        automation_client,
        email_worker,
        org_a=org_a,
        role_id=auditor_role_id,
        email=email,
    )
    first_token = invitation_token_from_email(email_sender.messages[0])
    now = datetime.now(UTC)
    new_expiry = now + timedelta(hours=12)
    async with owner_session_factory() as session:
        invitation = await session.get(OrganizationInvitation, uuid.UUID(invitation_id))
        assert invitation is not None
        invitation.expires_at = new_expiry
        await session.commit()

    assert await email_worker.enqueue_due_reminders(now) == 1
    assert await email_worker.process_next_reminder(now=now) is True
    assert len(email_sender.messages) == 2
    reminder = email_sender.messages[1]
    assert reminder.recipient == email
    assert reminder.subject.startswith("Reminder:")
    second_token = invitation_token_from_email(reminder)
    assert second_token != first_token
    assert await email_worker.process_next_reminder(now=now) is False
    assert await email_worker.enqueue_due_reminders(now) == 0

    async with owner_session_factory() as session:
        invitation = await session.get(OrganizationInvitation, uuid.UUID(invitation_id))
        assert invitation is not None
        assert invitation.expires_at == new_expiry
        stored_reminder = await session.scalar(
            select(InvitationEmailReminder).where(
                InvitationEmailReminder.invitation_id == uuid.UUID(invitation_id)
            )
        )
        assert stored_reminder is not None
        assert stored_reminder.status == "sent"
        assert stored_reminder.sent_at is not None
        reminder_events = list(
            await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == uuid.UUID(invitation_id),
                    AuditEvent.action == "invitation.email_reminder_sent",
                )
            )
        )
        assert len(reminder_events) == 1
        assert reminder_events[0].safe_metadata["delivery"] == "reminder"


@pytest.mark.asyncio
async def test_retention_cleanup_keeps_active_suppression_and_removes_old_records(
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
    email_worker: InvitationEmailWorker,
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]
    old = datetime.now(UTC) - timedelta(days=120)
    async with owner_session_factory() as session:
        session.add_all(
            [
                FailedEmailAddress(
                    tenant_id=org_a,
                    email="old.soft@example.test",
                    bounce_type="soft",
                    suppressed=False,
                    bounce_count=1,
                    first_bounced_at=old,
                    last_bounced_at=old,
                ),
                FailedEmailAddress(
                    tenant_id=org_a,
                    email="old.hard@example.test",
                    bounce_type="hard",
                    suppressed=True,
                    bounce_count=1,
                    first_bounced_at=old,
                    last_bounced_at=old,
                ),
            ]
        )
        await session.commit()

    deleted = await email_worker.run_retention_cleanup(datetime.now(UTC))
    assert deleted >= 1
    async with owner_session_factory() as session:
        remaining = set(
            await session.scalars(
                select(FailedEmailAddress.email).where(FailedEmailAddress.tenant_id == org_a)
            )
        )
        assert "old.soft@example.test" not in remaining
        assert "old.hard@example.test" in remaining


@pytest.mark.asyncio
async def test_my_permissions_endpoint_lists_current_membership_permissions(
    automation_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]
    admin = await automation_client.get(
        f"/api/v1/organizations/{org_a}/permissions/me", headers=headers("dev-acme-admin")
    )
    member = await automation_client.get(
        f"/api/v1/organizations/{org_a}/permissions/me", headers=headers("dev-acme-member")
    )
    assert admin.status_code == 200
    assert "user.manage" in admin.json()["items"]
    assert member.status_code == 200
    assert "user.manage" not in member.json()["items"]
