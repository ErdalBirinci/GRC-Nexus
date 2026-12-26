"""PostgreSQL integration tests for PDF dashboard exports and scheduled reports."""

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
from app.core.errors import AppError
from app.main import create_app
from app.modules.identity.models import Permission, Role, RolePermission
from app.modules.organizations.models import Organization
from app.modules.reporting.models import ReportSchedule, ReportScheduleRun
from app.report_scheduler import run_due_schedules

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def reporting_schedule_context(
    app_database_url: str,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> AsyncIterator[dict[str, object]]:
    async with owner_session_factory() as session:
        permission = await session.scalar(
            select(Permission).where(Permission.code == "report.schedule")
        )
        assert permission is not None
        for slug in ("synthetic-acme", "synthetic-globex"):
            role = await session.scalar(
                select(Role)
                .join(Organization, Organization.id == Role.tenant_id)
                .where(Organization.slug == slug, Role.name == "Organization Administrator")
            )
            assert role is not None
            existing = await session.get(
                RolePermission, {"role_id": role.id, "permission_id": permission.id}
            )
            if existing is None:
                session.add(
                    RolePermission(
                        role_id=role.id,
                        permission_id=permission.id,
                        tenant_id=role.tenant_id,
                    )
                )
        await session.commit()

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
            # These tables are not in the shared TRUNCATE fixture list yet.
            async with owner_session_factory() as session:
                await session.execute(text("DELETE FROM report_schedule_runs"))
                await session.execute(text("DELETE FROM report_schedules"))
                await session.commit()


@pytest.mark.asyncio
async def test_dashboard_pdf_export_and_permissions(
    reporting_schedule_context: dict[str, object],
) -> None:
    client = reporting_schedule_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = reporting_schedule_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    globex_id = phase1["organizations"]["synthetic-globex"]
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")

    denied = await client.get(f"{base}/reports/dashboard/export.pdf", headers=member)
    assert denied.status_code == 403

    for actor in (admin, auditor):
        response = await client.get(
            f"{base}/reports/dashboard/export.pdf?window_days=30", headers=actor
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert (
            'filename="grc-nexus-dashboard-synthetic-demo.pdf"'
            in response.headers["content-disposition"]
        )
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-data-classification"] == "synthetic-demo"
        assert response.content.startswith(b"%PDF-1.4")
        assert b"GRC Nexus Executive Dashboard" in response.content
        assert b"Synthetic Acme" in response.content
        assert b"/MediaBox [0 0 595.28 841.89]" in response.content
        assert response.content.endswith(b"%%EOF\n")

    bad_window = await client.get(
        f"{base}/reports/dashboard/export.pdf?window_days=6", headers=admin
    )
    assert bad_window.status_code == 422
    cross_tenant = await client.get(
        f"/api/v1/organizations/{globex_id}/reports/dashboard/export.pdf", headers=admin
    )
    assert cross_tenant.status_code == 403
    assert cross_tenant.json()["error"]["code"] == "tenant_access_denied"


@pytest.mark.asyncio
async def test_report_schedule_lifecycle_and_tenant_isolation(
    reporting_schedule_context: dict[str, object],
) -> None:
    client = reporting_schedule_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = reporting_schedule_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    globex_id = phase1["organizations"]["synthetic-globex"]
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    before = datetime.now(UTC)
    assert (await client.get(f"{base}/reports/schedules", headers=member)).status_code == 403
    assert (await client.get(f"{base}/reports/schedules", headers=auditor)).status_code == 403
    assert (
        await client.post(
            f"{base}/reports/schedules",
            headers=member,
            json={"name": "Denied schedule"},
        )
    ).status_code == 403

    create = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={
            "name": "  Monthly Board  ",
            "report_type": "dashboard",
            "format": "pdf",
            "cadence": "monthly",
            "hour_utc": 6,
            "enabled": True,
        },
    )
    assert create.status_code == 201, create.text
    schedule = create.json()
    schedule_id = schedule["id"]
    assert schedule["name"] == "Monthly Board"
    assert schedule["report_type"] == "dashboard"
    assert schedule["format"] == "pdf"
    assert schedule["cadence"] == "monthly"
    assert schedule["hour_utc"] == 6
    assert schedule["enabled"] is True
    assert schedule["last_run_at"] is None
    next_run = datetime.fromisoformat(schedule["next_run_at"].replace("Z", "+00:00"))
    assert next_run > before
    assert next_run.hour == 6
    assert next_run.minute == 0
    assert next_run.day == 1

    duplicate = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={"name": "Monthly Board"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    bad_combination = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={"name": "Bad PDF", "report_type": "controls", "format": "pdf"},
    )
    assert bad_combination.status_code == 422
    bad_hour = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={"name": "Bad hour", "hour_utc": 24},
    )
    assert bad_hour.status_code == 422
    blank_name = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={"name": "   "},
    )
    assert blank_name.status_code == 422

    csv_create = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={
            "name": "Daily controls CSV",
            "report_type": "controls",
            "format": "csv",
            "cadence": "daily",
            "hour_utc": 7,
        },
    )
    assert csv_create.status_code == 201, csv_create.text
    csv_schedule_id = csv_create.json()["id"]
    assert csv_create.json()["format"] == "csv"
    assert csv_create.json()["report_type"] == "controls"

    listing = await client.get(f"{base}/reports/schedules", headers=admin)
    assert listing.status_code == 200
    assert [item["name"] for item in listing.json()["items"]] == [
        "Daily controls CSV",
        "Monthly Board",
    ]

    update = await client.patch(
        f"{base}/reports/schedules/{schedule_id}",
        headers=admin,
        json={"name": "Weekly Board", "cadence": "weekly", "hour_utc": 8, "enabled": False},
    )
    assert update.status_code == 200, update.text
    updated = update.json()
    assert updated["name"] == "Weekly Board"
    assert updated["cadence"] == "weekly"
    assert updated["hour_utc"] == 8
    assert updated["enabled"] is False

    duplicate_update = await client.patch(
        f"{base}/reports/schedules/{schedule_id}",
        headers=admin,
        json={"name": "Daily controls CSV"},
    )
    assert duplicate_update.status_code == 409
    assert (
        await client.patch(f"{base}/reports/schedules/{schedule_id}", headers=admin, json={})
    ).status_code == 422
    assert (
        await client.patch(
            f"{base}/reports/schedules/{schedule_id}",
            headers=admin,
            json={"name": None},
        )
    ).status_code == 422
    invalid_update = await client.patch(
        f"{base}/reports/schedules/{csv_schedule_id}",
        headers=admin,
        json={"format": "pdf"},
    )
    assert invalid_update.status_code == 422

    # Another tenant cannot read, update or delete the schedule.
    globex_base = f"/api/v1/organizations/{globex_id}"
    globex_list = await client.get(f"{globex_base}/reports/schedules", headers=globex_admin)
    assert globex_list.status_code == 200
    assert globex_list.json()["items"] == []
    assert (
        await client.patch(
            f"{globex_base}/reports/schedules/{schedule_id}",
            headers=globex_admin,
            json={"name": "Stolen"},
        )
    ).status_code == 404
    assert (
        await client.delete(f"{globex_base}/reports/schedules/{schedule_id}", headers=globex_admin)
    ).status_code == 404

    deleted = await client.delete(f"{base}/reports/schedules/{csv_schedule_id}", headers=admin)
    assert deleted.status_code == 204
    assert (
        await client.delete(f"{base}/reports/schedules/{csv_schedule_id}", headers=admin)
    ).status_code == 404
    trailing = await client.get(f"{base}/reports/schedules", headers=admin)
    assert [item["id"] for item in trailing.json()["items"]] == [schedule_id]


@pytest.mark.asyncio
async def test_scheduler_runner_generates_exports_records_runs_and_handles_failures(
    reporting_schedule_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = reporting_schedule_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = reporting_schedule_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    owner_session_factory = reporting_schedule_context["owner_session_factory"]
    assert isinstance(owner_session_factory, async_sessionmaker)
    tmp_path = reporting_schedule_context["tmp_path"]
    assert isinstance(tmp_path, Path)
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    export_dir = tmp_path / "exports"
    fixed_now = datetime.now(UTC).replace(microsecond=0)

    pdf_schedule = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={
            "name": "Scheduled dashboard PDF",
            "report_type": "dashboard",
            "format": "pdf",
            "cadence": "daily",
            "hour_utc": 6,
        },
    )
    assert pdf_schedule.status_code == 201, pdf_schedule.text
    pdf_schedule_id = uuid.UUID(pdf_schedule.json()["id"])
    csv_schedule = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={
            "name": "Scheduled controls CSV",
            "report_type": "controls",
            "format": "csv",
            "cadence": "weekly",
            "hour_utc": 6,
        },
    )
    assert csv_schedule.status_code == 201, csv_schedule.text
    csv_schedule_id = uuid.UUID(csv_schedule.json()["id"])
    disabled_schedule = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={"name": "Disabled schedule", "enabled": False},
    )
    assert disabled_schedule.status_code == 201, disabled_schedule.text
    disabled_id = uuid.UUID(disabled_schedule.json()["id"])

    async with owner_session_factory() as session:
        for schedule_id in (pdf_schedule_id, csv_schedule_id, disabled_id):
            schedule = await session.get(ReportSchedule, schedule_id)
            assert schedule is not None
            schedule.next_run_at = fixed_now - timedelta(hours=1)
        await session.commit()

    result = await run_due_schedules(owner_session_factory, export_dir=export_dir, now=fixed_now)
    assert result.processed == 2
    assert result.succeeded == 2
    assert result.failed == 0

    async with owner_session_factory() as session:
        runs = list(
            await session.scalars(select(ReportScheduleRun).order_by(ReportScheduleRun.format))
        )
        assert [(run.format, run.status) for run in runs] == [
            ("csv", "success"),
            ("pdf", "success"),
        ]
        assert all(run.row_count > 0 for run in runs)
        assert all(run.error_code is None for run in runs)
        pdf_row = await session.get(ReportSchedule, pdf_schedule_id)
        csv_row = await session.get(ReportSchedule, csv_schedule_id)
        disabled_row = await session.get(ReportSchedule, disabled_id)
        assert pdf_row is not None and csv_row is not None and disabled_row is not None
        assert pdf_row.last_run_at == fixed_now
        assert csv_row.last_run_at == fixed_now
        assert pdf_row.next_run_at > fixed_now
        assert csv_row.next_run_at > fixed_now
        assert disabled_row.last_run_at is None

    pdf_files = list((export_dir / str(org_id) / str(pdf_schedule_id)).glob("*.pdf"))
    csv_files = list((export_dir / str(org_id) / str(csv_schedule_id)).glob("*.csv"))
    assert len(pdf_files) == 1
    assert pdf_files[0].read_bytes().startswith(b"%PDF-1.4")
    assert len(csv_files) == 1
    assert csv_files[0].read_text(encoding="utf-8").startswith("Control code,Title")
    assert not (export_dir / str(org_id) / str(disabled_id)).exists()

    # Running again at the same time does not duplicate exports.
    repeat = await run_due_schedules(owner_session_factory, export_dir=export_dir, now=fixed_now)
    assert repeat.processed == 0

    # A failing schedule records a failed run and advances its next run time.
    failing_schedule = await client.post(
        f"{base}/reports/schedules",
        headers=admin,
        json={
            "name": "Failing schedule",
            "report_type": "risks",
            "format": "csv",
            "cadence": "daily",
            "hour_utc": 6,
        },
    )
    assert failing_schedule.status_code == 201, failing_schedule.text
    failing_id = uuid.UUID(failing_schedule.json()["id"])
    async with owner_session_factory() as session:
        row = await session.get(ReportSchedule, failing_id)
        assert row is not None
        row.next_run_at = fixed_now - timedelta(minutes=5)
        await session.commit()

    async def _fail_export(*args: object, **kwargs: object) -> object:
        raise AppError(422, "synthetic_failure", "Synthetic scheduled export failure.")

    monkeypatch.setattr("app.report_scheduler.generate_scheduled_export", _fail_export)
    failed_result = await run_due_schedules(
        owner_session_factory, export_dir=export_dir, now=fixed_now
    )
    assert failed_result.processed == 1
    assert failed_result.failed == 1

    async with owner_session_factory() as session:
        failed_runs = list(
            await session.scalars(
                select(ReportScheduleRun).where(
                    ReportScheduleRun.schedule_id == failing_id,
                    ReportScheduleRun.status == "failed",
                )
            )
        )
        assert len(failed_runs) == 1
        assert failed_runs[0].error_code == "synthetic_failure"
        assert failed_runs[0].row_count == 0
        failed_row = await session.get(ReportSchedule, failing_id)
        assert failed_row is not None
        assert failed_row.last_run_at == fixed_now
        assert failed_row.next_run_at > fixed_now
