"""PostgreSQL integration tests for scheduled report email delivery."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.reporting.models import ReportSchedule, ReportScheduleRun
from app.report_scheduler import run_due_schedules
from tests.email_fake import RecordingEmailSender

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def reporting_context(
    app_database_url: str,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> AsyncIterator[dict[str, object]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        evidence_storage_path=str(tmp_path / "evidence"),
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        try:
            yield {
                "client": client,
                "phase1": phase1_data,
                "owner_session_factory": owner_session_factory,
                "tmp_path": tmp_path,
            }
        finally:
            await application.state.engine.dispose()


async def _create_due_schedule(
    context: dict[str, object],
    *,
    schedule_name: str,
    now: datetime,
) -> tuple[uuid.UUID, uuid.UUID]:
    client = context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = context["phase1"]
    assert isinstance(phase1, dict)
    org_id = uuid.UUID(str(phase1["organizations"]["synthetic-acme"]))
    base = f"/api/v1/organizations/{org_id}"
    create = await client.post(
        f"{base}/reports/schedules",
        headers=headers("dev-acme-admin"),
        json={
            "name": schedule_name,
            "report_type": "controls",
            "format": "csv",
            "cadence": "daily",
            "hour_utc": 6,
        },
    )
    assert create.status_code == 201, create.text
    schedule_id = uuid.UUID(create.json()["id"])
    owner_session_factory = context["owner_session_factory"]
    assert isinstance(owner_session_factory, async_sessionmaker)
    async with owner_session_factory() as session:
        schedule = await session.get(ReportSchedule, schedule_id)
        assert schedule is not None
        schedule.next_run_at = now - timedelta(minutes=5)
        await session.commit()
    return org_id, schedule_id


async def _latest_run_audit_metadata(
    context: dict[str, object], schedule_id: uuid.UUID
) -> dict[str, object]:
    owner_session_factory = context["owner_session_factory"]
    assert isinstance(owner_session_factory, async_sessionmaker)
    async with owner_session_factory() as session:
        event = await session.scalar(
            select(AuditEvent)
            .where(
                AuditEvent.action == "report.schedule_run_succeeded",
                AuditEvent.entity_id == schedule_id,
            )
            .order_by(AuditEvent.occurred_at.desc())
        )
        assert event is not None
        return dict(event.safe_metadata)


@pytest.mark.asyncio
async def test_scheduled_report_email_is_sent_to_schedule_creator(
    reporting_context: dict[str, object],
) -> None:
    fixed_now = datetime.now(UTC).replace(microsecond=0)
    org_id, schedule_id = await _create_due_schedule(
        reporting_context, schedule_name="Weekly controls email", now=fixed_now
    )
    owner_session_factory = reporting_context["owner_session_factory"]
    assert isinstance(owner_session_factory, async_sessionmaker)
    export_dir = Path(str(reporting_context["tmp_path"])) / "exports"
    sender = RecordingEmailSender()

    result = await run_due_schedules(
        owner_session_factory,
        export_dir=export_dir,
        now=fixed_now,
        email_sender=sender,
    )
    assert result.processed == 1
    assert result.succeeded == 1
    assert result.failed == 0
    assert len(sender.messages) == 1
    message = sender.messages[0]
    assert message.recipient == "admin@synthetic-acme.test"
    assert message.subject == "GRC Nexus scheduled report: Weekly controls email"
    assert "Synthetic Acme" in message.text_body
    assert "Report type: controls" in message.text_body
    assert "Format: CSV" in message.text_body
    assert "Rows:" in message.text_body
    assert "Synthetic demo data only" in message.text_body
    assert "Weekly controls email" in message.html_body
    assert message.headers == (("X-Data-Classification", "synthetic-demo"),)

    metadata = await _latest_run_audit_metadata(reporting_context, schedule_id)
    assert metadata["email_status"] == "sent"
    assert metadata["row_count"] > 0

    async with owner_session_factory() as session:
        runs = list(
            await session.scalars(
                select(ReportScheduleRun).where(ReportScheduleRun.schedule_id == schedule_id)
            )
        )
        assert [(run.status, run.format) for run in runs] == [("success", "csv")]
    files = list((export_dir / str(org_id) / str(schedule_id)).glob("*.csv"))
    assert len(files) == 1


@pytest.mark.asyncio
async def test_scheduled_report_email_is_skipped_without_sender(
    reporting_context: dict[str, object],
) -> None:
    fixed_now = datetime.now(UTC).replace(microsecond=0)
    _org_id, schedule_id = await _create_due_schedule(
        reporting_context, schedule_name="Skipped email schedule", now=fixed_now
    )
    owner_session_factory = reporting_context["owner_session_factory"]
    assert isinstance(owner_session_factory, async_sessionmaker)
    export_dir = Path(str(reporting_context["tmp_path"])) / "exports"

    result = await run_due_schedules(owner_session_factory, export_dir=export_dir, now=fixed_now)
    assert result.processed == 1
    assert result.succeeded == 1
    metadata = await _latest_run_audit_metadata(reporting_context, schedule_id)
    assert metadata["email_status"] == "skipped"


@pytest.mark.asyncio
async def test_scheduled_report_email_failure_keeps_export_and_run(
    reporting_context: dict[str, object],
) -> None:
    fixed_now = datetime.now(UTC).replace(microsecond=0)
    org_id, schedule_id = await _create_due_schedule(
        reporting_context, schedule_name="Failed email schedule", now=fixed_now
    )
    owner_session_factory = reporting_context["owner_session_factory"]
    assert isinstance(owner_session_factory, async_sessionmaker)
    export_dir = Path(str(reporting_context["tmp_path"])) / "exports"
    sender = RecordingEmailSender()
    sender.fail_delivery = True

    result = await run_due_schedules(
        owner_session_factory,
        export_dir=export_dir,
        now=fixed_now,
        email_sender=sender,
    )
    assert result.processed == 1
    assert result.succeeded == 1
    assert result.failed == 0
    assert sender.messages == []
    metadata = await _latest_run_audit_metadata(reporting_context, schedule_id)
    assert metadata["email_status"] == "failed"
    files = list((export_dir / str(org_id) / str(schedule_id)).glob("*.csv"))
    assert len(files) == 1
