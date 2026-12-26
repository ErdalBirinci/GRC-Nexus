"""PostgreSQL integration tests for durable jobs and scheduling."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.core.errors import AppError
from app.core.tenant_context import set_current_tenant_setting
from app.main import create_app
from app.modules.automations import service as automation_service
from app.modules.jobs.models import Job
from app.worker import run_due_work

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def jobs_context(
    app_database_url: str,
    database_url: str,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> AsyncIterator[dict[str, object]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        database_admin_url=database_url,
        evidence_storage_path=str(tmp_path / "evidence"),
        integration_allowed_hosts="api.synthetic.test",
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    app_engine = create_engine(settings)
    app_sessions = create_session_factory(app_engine)
    admin_engine = create_engine(settings, admin=True)
    admin_sessions = create_session_factory(admin_engine)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "client": client,
            "settings": settings,
            "phase1": phase1_data,
            "owner_sessions": owner_session_factory,
            "app_sessions": app_sessions,
            "admin_sessions": admin_sessions,
        }
    await admin_engine.dispose()
    await app_engine.dispose()
    await application.state.engine.dispose()


async def _set_integration_due(
    owner_sessions: async_sessionmaker[AsyncSession], integration_id: str, when: datetime
) -> None:
    async with owner_sessions() as session, session.begin():
        await session.execute(
            text("UPDATE integrations SET next_sync_at = :when WHERE id = :id"),
            {"when": when, "id": uuid.UUID(integration_id)},
        )


async def _set_workflow_due(
    owner_sessions: async_sessionmaker[AsyncSession], workflow_id: str, when: datetime
) -> None:
    async with owner_sessions() as session, session.begin():
        await session.execute(
            text("UPDATE automation_workflows SET next_run_at = :when WHERE id = :id"),
            {"when": when, "id": uuid.UUID(workflow_id)},
        )


async def test_schedule_fields_validation_and_worker_execution(
    jobs_context: dict[str, object],
) -> None:
    client = jobs_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = jobs_context["phase1"]
    assert isinstance(phase1, dict)
    owner_sessions = jobs_context["owner_sessions"]
    assert callable(owner_sessions)
    settings = jobs_context["settings"]
    assert isinstance(settings, Settings)
    app_sessions = jobs_context["app_sessions"]
    assert callable(app_sessions)
    admin_sessions = jobs_context["admin_sessions"]
    assert callable(admin_sessions)

    # Use owner sessions from the clean database fixture via app role for worker checks.
    org_a = phase1["organizations"]["synthetic-acme"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    base_integrations = "/api/v1/integrations"
    base_automations = "/api/v1/automations"

    invalid_interval = await client.post(
        base_integrations,
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "entra-id",
            "name": "Synthetic scheduled invalid",
            "sync_interval_minutes": 4,
        },
    )
    assert invalid_interval.status_code == 422

    created = await client.post(
        base_integrations,
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "entra-id",
            "name": "Synthetic scheduled directory",
            "sync_interval_minutes": 60,
        },
    )
    assert created.status_code == 201, created.text
    integration = created.json()
    integration_id = integration["id"]
    assert integration["sync_interval_minutes"] == 60
    assert integration["next_sync_at"] is not None

    paused = await client.patch(
        f"{base_integrations}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={"status": "inactive"},
    )
    assert paused.status_code == 200, paused.text
    assert paused.json()["next_sync_at"] is None
    resumed = await client.patch(
        f"{base_integrations}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={"status": "active"},
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["next_sync_at"] is not None
    unscheduled = await client.patch(
        f"{base_integrations}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={"sync_interval_minutes": None},
    )
    assert unscheduled.status_code == 200, unscheduled.text
    assert unscheduled.json()["sync_interval_minutes"] is None
    assert unscheduled.json()["next_sync_at"] is None

    missing_interval = await client.post(
        f"{base_automations}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "manual-operator-reminder",
            "name": "Synthetic missing schedule",
            "trigger_type": "scheduled",
        },
    )
    assert missing_interval.status_code == 422
    unexpected_interval = await client.post(
        f"{base_automations}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "manual-operator-reminder",
            "name": "Synthetic unexpected schedule",
            "schedule_interval_minutes": 30,
        },
    )
    assert unexpected_interval.status_code == 422

    workflow_created = await client.post(
        f"{base_automations}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "manual-operator-reminder",
            "name": "Synthetic scheduled reminder",
            "trigger_type": "scheduled",
            "schedule_interval_minutes": 30,
        },
    )
    assert workflow_created.status_code == 201, workflow_created.text
    workflow = workflow_created.json()
    workflow_id = workflow["id"]
    assert workflow["trigger_type"] == "scheduled"
    assert workflow["schedule_interval_minutes"] == 30
    assert workflow["next_run_at"] is not None

    manual_run = await client.post(
        f"{base_automations}/workflows/{workflow_id}/runs",
        headers=admin,
        params=acme_params,
    )
    assert manual_run.status_code == 409
    assert manual_run.json()["error"]["code"] == "workflow_not_manual"

    rescheduled = await client.patch(
        f"{base_automations}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"schedule_interval_minutes": 45},
    )
    assert rescheduled.status_code == 200, rescheduled.text
    assert rescheduled.json()["schedule_interval_minutes"] == 45
    assert rescheduled.json()["next_run_at"] != workflow["next_run_at"]
    deactivated = await client.patch(
        f"{base_automations}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"status": "inactive"},
    )
    assert deactivated.status_code == 200, deactivated.text
    assert deactivated.json()["next_run_at"] is None
    activated = await client.patch(
        f"{base_automations}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"status": "active"},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["next_run_at"] is not None
    non_scheduled_update = await client.patch(
        f"{base_automations}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"schedule_interval_minutes": None},
    )
    assert non_scheduled_update.status_code == 422

    # Put one integration back on a schedule and make both schedules due.
    rescheduled_integration = await client.patch(
        f"{base_integrations}/{integration_id}",
        headers=admin,
        params=acme_params,
        json={"sync_interval_minutes": 60},
    )
    assert rescheduled_integration.status_code == 200, rescheduled_integration.text
    reference = datetime.now(UTC) + timedelta(seconds=5)
    await _set_integration_due(owner_sessions, integration_id, reference - timedelta(minutes=1))
    await _set_workflow_due(owner_sessions, workflow_id, reference - timedelta(minutes=1))

    result = await run_due_work(
        app_sessions,
        admin_sessions,
        settings=settings,
        now=reference,
        worker_id="test-worker",
    )
    assert result.enqueued == 2
    assert result.processed == 2
    assert result.succeeded == 2
    assert result.failed == 0

    async with app_sessions() as session:
        await set_current_tenant_setting(session, org_a)
        jobs = list(await session.scalars(select(Job).order_by(Job.created_at)))
    assert {job.job_type for job in jobs} == {"integration_sync", "automation_workflow"}
    assert all(job.status == "completed" for job in jobs)
    assert all(job.attempts == 1 for job in jobs)
    assert all(
        set(job.payload) <= {"actor_membership_id", "integration_id", "workflow_id"} for job in jobs
    )

    async with app_sessions() as session:
        await set_current_tenant_setting(session, org_a)
        run_rows = (
            await session.execute(
                text(
                    "SELECT trigger, status FROM integration_sync_runs "
                    "WHERE integration_id = :id ORDER BY started_at DESC"
                ),
                {"id": uuid.UUID(integration_id)},
            )
        ).all()
        workflow_runs = (
            await session.execute(
                text(
                    "SELECT trigger, status FROM automation_runs "
                    "WHERE workflow_id = :id ORDER BY started_at DESC"
                ),
                {"id": uuid.UUID(workflow_id)},
            )
        ).all()
        integration_next = await session.scalar(
            text("SELECT next_sync_at FROM integrations WHERE id = :id"),
            {"id": uuid.UUID(integration_id)},
        )
        workflow_next = await session.scalar(
            text("SELECT next_run_at FROM automation_workflows WHERE id = :id"),
            {"id": uuid.UUID(workflow_id)},
        )
    assert run_rows[0][0] == "scheduled"
    assert run_rows[0][1] == "completed"
    assert workflow_runs[0][0] == "scheduled"
    assert workflow_runs[0][1] == "completed"
    assert integration_next is not None and integration_next > reference
    assert workflow_next is not None and workflow_next > reference

    # Jobs endpoint is permission-aware and never exposes payload details.
    jobs_list = await client.get("/api/v1/jobs", headers=member, params=acme_params)
    assert jobs_list.status_code == 200, jobs_list.text
    jobs_body = jobs_list.json()
    assert jobs_body["total"] == 2
    assert "payload" not in jobs_body["items"][0]
    foreign_jobs = await client.get("/api/v1/jobs", headers=globex_admin, params=acme_params)
    assert foreign_jobs.status_code == 403

    # Failed jobs retry with backoff and then succeed.
    original = automation_service.run_scheduled_workflow

    async def failing(*_args: object, **_kwargs: object) -> object:
        raise AppError(500, "synthetic_failure", "Synthetic worker failure.")

    automation_service.run_scheduled_workflow = failing  # type: ignore[assignment]
    retry_reference = reference + timedelta(minutes=1)
    await _set_workflow_due(owner_sessions, workflow_id, retry_reference - timedelta(minutes=1))
    try:
        failed_result = await run_due_work(
            app_sessions,
            admin_sessions,
            settings=settings,
            now=retry_reference,
            worker_id="test-worker-retry",
        )
    finally:
        automation_service.run_scheduled_workflow = original
    assert failed_result.enqueued == 1
    assert failed_result.failed == 1
    async with app_sessions() as session:
        await set_current_tenant_setting(session, org_a)
        queued = await session.scalar(
            select(Job).where(Job.status == "queued").order_by(Job.created_at.desc()).limit(1)
        )
    assert queued is not None
    assert queued.attempts == 1
    assert queued.last_error == "synthetic_failure: Synthetic worker failure."
    assert queued.available_at > retry_reference

    retry_time = queued.available_at + timedelta(seconds=1)
    retry_result = await run_due_work(
        app_sessions,
        admin_sessions,
        settings=settings,
        now=retry_time,
        worker_id="test-worker-retry",
    )
    assert retry_result.enqueued == 0
    assert retry_result.succeeded == 1
    async with app_sessions() as session:
        await set_current_tenant_setting(session, org_a)
        completed = await session.scalar(select(Job).where(Job.id == queued.id))
    assert completed is not None
    assert completed.status == "completed"
    assert completed.attempts == 2
    assert completed.last_error is None
