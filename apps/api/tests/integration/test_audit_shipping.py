"""PostgreSQL integration tests for the durable audit outbox and shipper."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.audit_shipper import AuditOutbox, process_once
from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.tenant_context import set_current_tenant_setting

pytestmark = pytest.mark.integration


@pytest.fixture
async def clean_outbox(
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[None]:
    async with owner_session_factory() as session, session.begin():
        await session.execute(text("DELETE FROM audit_outbox"))
    yield
    async with owner_session_factory() as session, session.begin():
        await session.execute(text("DELETE FROM audit_outbox"))


async def _insert_audit_event(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    membership_id: uuid.UUID,
    action: str = "control.created",
) -> uuid.UUID:
    entity_id = uuid.uuid4()
    async with session_factory() as session, session.begin():
        await set_current_tenant_setting(session, tenant_id)
        event = AuditEvent(
            tenant_id=tenant_id,
            actor_user_id=user_id,
            actor_membership_id=membership_id,
            action=action,
            entity_type="control",
            entity_id=entity_id,
            request_id="req-outbox-test",
            safe_metadata={"fields": ["name"], "source": "synthetic"},
        )
        session.add(event)
        await session.flush()
        return event.id


async def test_audit_event_insert_creates_safe_outbox_row(
    app_database_url: str,
    owner_session_factory: async_sessionmaker[AsyncSession],
    phase1_data: dict[str, object],
    clean_outbox: None,
) -> None:
    org_a = phase1_data["organizations"]["synthetic-acme"]  # type: ignore[index]
    users = phase1_data["users"]  # type: ignore[index]
    memberships = phase1_data["memberships"]  # type: ignore[index]
    assert isinstance(org_a, uuid.UUID)
    user_id = users["dev-acme-admin"]
    membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    assert isinstance(user_id, uuid.UUID)
    assert isinstance(membership_id, uuid.UUID)

    event_id = await _insert_audit_event(
        owner_session_factory,
        tenant_id=org_a,
        user_id=user_id,
        membership_id=membership_id,
    )

    async with owner_session_factory() as session, session.begin():
        await set_current_tenant_setting(session, org_a)
        row = await session.scalar(
            select(AuditOutbox).where(AuditOutbox.audit_event_id == event_id)
        )
        assert row is not None
        assert row.tenant_id == org_a
        assert row.status == "pending"
        assert row.attempts == 0
        payload = dict(row.payload)
        assert payload["audit_event_id"] == str(event_id)
        assert payload["tenant_id"] == str(org_a)
        assert payload["action"] == "control.created"
        assert payload["entity_type"] == "control"
        assert payload["request_id"] == "req-outbox-test"
        assert payload["safe_metadata"] == {"fields": ["name"], "source": "synthetic"}
        assert "source_ip" not in payload
        assert "integrity_reference" not in payload

    # The runtime app role must not read the outbox directly.
    async with owner_session_factory() as session:
        can_select = await session.scalar(
            text("SELECT has_table_privilege('grc_nexus_app_test', 'audit_outbox', 'SELECT')")
        )
        assert can_select is False

    async with owner_session_factory() as session:
        rls = (
            await session.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE relname = 'audit_outbox'"
                )
            )
        ).one()
        assert rls == (True, True)


@pytest.mark.asyncio
async def test_shipper_delivers_file_sink_and_marks_shipped(
    owner_session_factory: async_sessionmaker[AsyncSession],
    phase1_data: dict[str, object],
    clean_outbox: None,
    tmp_path: Path,
) -> None:
    org_a = phase1_data["organizations"]["synthetic-acme"]  # type: ignore[index]
    users = phase1_data["users"]  # type: ignore[index]
    memberships = phase1_data["memberships"]  # type: ignore[index]
    assert isinstance(org_a, uuid.UUID)
    user_id = users["dev-acme-admin"]
    membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    assert isinstance(user_id, uuid.UUID)
    assert isinstance(membership_id, uuid.UUID)

    first_event = await _insert_audit_event(
        owner_session_factory,
        tenant_id=org_a,
        user_id=user_id,
        membership_id=membership_id,
    )
    second_event = await _insert_audit_event(
        owner_session_factory,
        tenant_id=org_a,
        user_id=user_id,
        membership_id=membership_id,
        action="control.updated",
    )
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url="postgresql+asyncpg://app:pw@db.test:5432/grc_nexus",
        audit_shipper_file_path=str(tmp_path / "audit-outbox.jsonl"),
        log_level="WARNING",
    )
    now = datetime.now(UTC)

    result = await process_once(
        settings,
        session_factory=owner_session_factory,
        now=now,
        worker_id="test-shipper",
    )

    assert result.claimed >= 2
    assert result.shipped == result.claimed
    assert result.failed == 0
    assert result.dead_lettered == 0

    lines = (tmp_path / "audit-outbox.jsonl").read_text(encoding="utf-8").splitlines()
    shipped_ids = {json.loads(line)["audit_event_id"] for line in lines}
    assert str(first_event) in shipped_ids
    assert str(second_event) in shipped_ids

    async with owner_session_factory() as session, session.begin():
        await set_current_tenant_setting(session, org_a)
        rows = list(
            await session.scalars(
                select(AuditOutbox).where(
                    AuditOutbox.audit_event_id.in_([first_event, second_event])
                )
            )
        )
        assert {row.status for row in rows} == {"shipped"}
        assert all(row.shipped_at is not None for row in rows)
        assert all(row.locked_by is None for row in rows)

    # A second run claims nothing for the already shipped events.
    again = await process_once(
        settings,
        session_factory=owner_session_factory,
        now=now,
        worker_id="test-shipper",
    )
    assert again.shipped == 0
    assert again.failed == 0
    assert again.dead_lettered == 0

    async with owner_session_factory() as session, session.begin():
        await session.execute(delete(AuditOutbox).where(AuditOutbox.tenant_id == org_a))
