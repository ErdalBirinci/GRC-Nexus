"""PostgreSQL integration tests for the Automation Engine."""

import base64
import secrets
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app
from app.modules.automations import service as automation_service
from app.modules.integrations import connectors
from app.modules.integrations.connectors import ConnectorSyncOutcome

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def automation_context(
    database_url: str,
    app_database_url: str,
    phase1_data: dict[str, object],
    tmp_path: Path,
) -> AsyncIterator[dict[str, object]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        evidence_storage_path=str(tmp_path / "evidence"),
        integration_encryption_key=base64.b64encode(secrets.token_bytes(32)).decode(),
        integration_allowed_hosts="api.synthetic.test",
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    owner_engine = create_engine(
        Settings(
            _env_file=None,
            app_env=AppEnvironment.TEST,
            auth_mode=AuthMode.DISABLED,
            database_url=database_url,
            log_level="WARNING",
        )
    )
    owner_sessions = create_session_factory(owner_engine)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "client": client,
            "application": application,
            "phase1": phase1_data,
            "owner_sessions": owner_sessions,
        }
    await owner_engine.dispose()
    await application.state.engine.dispose()


async def _integration_items(
    client: httpx.AsyncClient, admin: dict[str, str], params: dict[str, str]
) -> dict[str, dict[str, object]]:
    response = await client.get("/api/v1/integrations", headers=admin, params=params)
    assert response.status_code == 200, response.text
    return {item["name"]: item for item in response.json()["items"]}


async def _automation_notifications(
    owner_sessions: async_sessionmaker[AsyncSession], tenant_id: object
) -> list[tuple[object, ...]]:
    async with owner_sessions() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT title, body, category, link_path, recipient_membership_id "
                    "FROM notifications WHERE tenant_id = :tenant_id AND category = 'automation' "
                    "ORDER BY title"
                ),
                {"tenant_id": tenant_id},
            )
        ).all()
    return [tuple(row) for row in rows]


async def _audit_actions(
    owner_sessions: async_sessionmaker[AsyncSession], tenant_id: object
) -> list[str]:
    async with owner_sessions() as session:
        rows = (
            await session.scalars(
                text(
                    "SELECT action FROM audit_events WHERE tenant_id = :tenant_id "
                    "AND action LIKE 'automation.%' ORDER BY action"
                ),
                {"tenant_id": tenant_id},
            )
        ).all()
    return list(rows)


async def test_templates_seeded_workflows_permissions_and_tenant_scope(
    automation_context: dict[str, object],
) -> None:
    client = automation_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = automation_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    base = "/api/v1/automations"

    missing_org = await client.get(f"{base}/templates", headers=admin)
    assert missing_org.status_code == 422
    forbidden_org = await client.get(f"{base}/templates", headers=admin, params=globex_params)
    assert forbidden_org.status_code == 403

    templates = await client.get(f"{base}/templates", headers=member, params=acme_params)
    assert templates.status_code == 200, templates.text
    by_key = {item["key"]: item for item in templates.json()["items"]}
    assert set(by_key) == {
        "sync-failure-alert",
        "sync-completion-digest",
        "inactive-integration-review",
        "manual-operator-reminder",
    }
    failure_template = by_key["sync-failure-alert"]
    assert failure_template["trigger_type"] == "integration_sync_failed"
    assert failure_template["integration_scope_allowed"] is True
    assert failure_template["steps"][0]["action"] == "notify"
    inactive_template = by_key["inactive-integration-review"]
    assert inactive_template["trigger_type"] == "manual"
    assert inactive_template["integration_scope_allowed"] is False
    assert [step["action"] for step in inactive_template["steps"]] == [
        "count_inactive_integrations",
        "notify",
    ]

    acme_workflows = await client.get(f"{base}/workflows", headers=auditor, params=acme_params)
    assert acme_workflows.status_code == 200, acme_workflows.text
    acme_body = acme_workflows.json()
    assert acme_body["total"] == 2
    acme_by_name = {item["name"]: item for item in acme_body["items"]}
    seeded_failure = acme_by_name["Synthetic sync failure alert"]
    assert seeded_failure["template_key"] == "sync-failure-alert"
    assert seeded_failure["template_name"] == "Sync failure alert"
    assert seeded_failure["trigger_type"] == "integration_sync_failed"
    assert seeded_failure["integration_name"] == "Synthetic Entra ID directory"
    assert seeded_failure["recipient"]["display_name"] == "Acme Synthetic Administrator"
    assert seeded_failure["recipient_is_default"] is True
    assert seeded_failure["status"] == "active"
    assert seeded_failure["run_count"] == 0
    assert seeded_failure["last_run_status"] is None
    assert seeded_failure["last_run_at"] is None
    assert "Synthetic inactive integration review" in acme_by_name

    globex_workflows = await client.get(
        f"{base}/workflows", headers=globex_admin, params=globex_params
    )
    assert globex_workflows.status_code == 200
    assert [item["name"] for item in globex_workflows.json()["items"]] == [
        "Synthetic sync completion digest"
    ]

    hidden = await client.get(
        f"{base}/workflows/{seeded_failure['id']}", headers=globex_admin, params=globex_params
    )
    assert hidden.status_code == 404
    hidden_patch = await client.patch(
        f"{base}/workflows/{seeded_failure['id']}",
        headers=globex_admin,
        params=globex_params,
        json={"status": "inactive"},
    )
    assert hidden_patch.status_code == 404
    hidden_run = await client.post(
        f"{base}/workflows/{seeded_failure['id']}/runs",
        headers=globex_admin,
        params=globex_params,
    )
    assert hidden_run.status_code == 404
    globex_runs = await client.get(f"{base}/runs", headers=globex_admin, params=globex_params)
    assert globex_runs.status_code == 200
    assert globex_runs.json()["total"] == 0

    create_payload = {
        "template_key": "manual-operator-reminder",
        "name": "Synthetic denied create",
    }
    for denied in (member, auditor):
        assert (
            await client.post(
                f"{base}/workflows", headers=denied, params=acme_params, json=create_payload
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"{base}/workflows/{seeded_failure['id']}",
                headers=denied,
                params=acme_params,
                json={"status": "inactive"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"{base}/workflows/{seeded_failure['id']}/runs",
                headers=denied,
                params=acme_params,
            )
        ).status_code == 403
        assert (
            await client.post(
                f"{base}/runs/{uuid.uuid4()}/retry", headers=denied, params=acme_params
            )
        ).status_code == 403

    member_runs = await client.get(f"{base}/runs", headers=member, params=acme_params)
    assert member_runs.status_code == 200
    assert member_runs.json()["total"] == 0
    member_run_detail = await client.get(
        f"{base}/runs/{uuid.uuid4()}", headers=member, params=acme_params
    )
    assert member_run_detail.status_code == 404


async def test_workflow_crud_manual_run_notification_and_audit(
    automation_context: dict[str, object],
) -> None:
    client = automation_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = automation_context["phase1"]
    assert isinstance(phase1, dict)
    owner_sessions = automation_context["owner_sessions"]
    assert callable(owner_sessions)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    globex_admin = headers("dev-globex-admin")
    globex_params = {"organization_id": str(org_b)}
    base = "/api/v1/automations"
    admin_membership_id = phase1["memberships"][("synthetic-acme", "dev-acme-admin")]
    member_membership_id = phase1["memberships"][("synthetic-acme", "dev-acme-member")]
    globex_membership_id = phase1["memberships"][("synthetic-globex", "dev-globex-admin")]

    integrations = await _integration_items(client, admin, acme_params)
    entra_id = integrations["Synthetic Entra ID directory"]["id"]
    github_id = integrations["Synthetic GitHub organization"]["id"]
    globex_integrations = await _integration_items(client, globex_admin, globex_params)
    globex_okta_id = globex_integrations["Synthetic Okta tenant"]["id"]

    unknown = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={"template_key": "no-such-template", "name": "Synthetic unknown"},
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "unknown_template"

    manual_scoped = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "inactive-integration-review",
            "name": "Synthetic manual scoped",
            "integration_id": entra_id,
        },
    )
    assert manual_scoped.status_code == 422
    assert manual_scoped.json()["error"]["code"] == "validation_error"

    foreign_integration = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "sync-completion-digest",
            "name": "Synthetic foreign integration",
            "integration_id": globex_okta_id,
        },
    )
    assert foreign_integration.status_code == 422
    foreign_recipient = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "manual-operator-reminder",
            "name": "Synthetic foreign recipient",
            "recipient_membership_id": str(globex_membership_id),
        },
    )
    assert foreign_recipient.status_code == 422

    created = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "inactive-integration-review",
            "name": "Synthetic inactive check",
            "recipient_membership_id": str(member_membership_id),
        },
    )
    assert created.status_code == 201, created.text
    workflow = created.json()
    workflow_id = workflow["id"]
    assert workflow["trigger_type"] == "manual"
    assert workflow["integration_id"] is None
    assert workflow["recipient"]["id"] == str(member_membership_id)
    assert workflow["recipient_is_default"] is False
    assert workflow["status"] == "active"
    assert workflow["created_by"]["id"] == str(admin_membership_id)
    assert workflow["run_count"] == 0

    duplicate = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "manual-operator-reminder",
            "name": "Synthetic inactive check",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    scoped = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "sync-failure-alert",
            "name": "Synthetic scoped failure",
            "integration_id": github_id,
        },
    )
    assert scoped.status_code == 201, scoped.text
    assert scoped.json()["integration_name"] == "Synthetic GitHub organization"
    assert scoped.json()["recipient_is_default"] is True

    search = await client.get(
        f"{base}/workflows", headers=admin, params={**acme_params, "search": "inactive check"}
    )
    assert search.status_code == 200
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["name"] == "Synthetic inactive check"
    manual_filter = await client.get(
        f"{base}/workflows", headers=admin, params={**acme_params, "trigger_type": "manual"}
    )
    assert manual_filter.status_code == 200
    assert manual_filter.json()["total"] == 2

    assert (
        await client.patch(
            f"{base}/workflows/{workflow_id}", headers=admin, params=acme_params, json={}
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{base}/workflows/{workflow_id}",
            headers=admin,
            params=acme_params,
            json={"name": "   "},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{base}/workflows/{workflow_id}",
            headers=admin,
            params=acme_params,
            json={"status": None},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{base}/workflows/{workflow_id}",
            headers=admin,
            params=acme_params,
            json={"integration_id": entra_id},
        )
    ).status_code == 422

    renamed = await client.patch(
        f"{base}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"name": "Synthetic inactive check v2"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Synthetic inactive check v2"
    deactivated = await client.patch(
        f"{base}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"status": "inactive"},
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["status"] == "inactive"
    inactive_run = await client.post(
        f"{base}/workflows/{workflow_id}/runs", headers=admin, params=acme_params
    )
    assert inactive_run.status_code == 409
    assert inactive_run.json()["error"]["code"] == "workflow_inactive"
    reactivated = await client.patch(
        f"{base}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"status": "active"},
    )
    assert reactivated.status_code == 200

    run_response = await client.post(
        f"{base}/workflows/{workflow_id}/runs", headers=admin, params=acme_params
    )
    assert run_response.status_code == 201, run_response.text
    run = run_response.json()
    run_id = run["id"]
    assert run["workflow_id"] == workflow_id
    assert run["workflow_name"] == "Synthetic inactive check v2"
    assert run["template_key"] == "inactive-integration-review"
    assert run["trigger"] == "manual"
    assert run["status"] == "completed"
    assert run["attempt"] == 1
    assert run["retried_from_run_id"] is None
    assert run["steps_total"] == 2
    assert run["steps_succeeded"] == 2
    assert run["error_message"] is None
    assert run["trigger_payload"] == {"manual": True}
    assert [step["action"] for step in run["steps"]] == [
        "count_inactive_integrations",
        "notify",
    ]
    assert [step["status"] for step in run["steps"]] == ["succeeded", "succeeded"]
    assert run["steps"][0]["message"] == "0 inactive integration(s) found."
    assert run["steps"][1]["message"] == "In-app notification created."
    assert run["triggered_by"]["id"] == str(admin_membership_id)

    detail = await client.get(f"{base}/runs/{run_id}", headers=admin, params=acme_params)
    assert detail.status_code == 200
    assert detail.json()["id"] == run_id
    assert len(detail.json()["steps"]) == 2

    runs_by_workflow = await client.get(
        f"{base}/runs", headers=admin, params={**acme_params, "workflow_id": workflow_id}
    )
    assert runs_by_workflow.status_code == 200
    assert runs_by_workflow.json()["total"] == 1
    workflow_after = await client.get(
        f"{base}/workflows/{workflow_id}", headers=admin, params=acme_params
    )
    assert workflow_after.status_code == 200
    assert workflow_after.json()["run_count"] == 1
    assert workflow_after.json()["last_run_status"] == "completed"
    assert workflow_after.json()["last_run_at"] is not None
    failed_filter = await client.get(
        f"{base}/runs", headers=admin, params={**acme_params, "status": "failed"}
    )
    assert failed_filter.status_code == 200
    assert failed_filter.json()["total"] == 0

    notifications = await _automation_notifications(owner_sessions, org_a)
    titles = [row[0] for row in notifications]
    assert "Inactive integration review" in titles
    first_notification = next(
        row for row in notifications if row[0] == "Inactive integration review"
    )
    assert "found 0 inactive integration(s)" in str(first_notification[1])
    assert "Synthetic inactive check v2" in str(first_notification[1])
    assert first_notification[2] == "automation"
    assert first_notification[3] == "/integrations"
    assert str(first_notification[4]) == str(member_membership_id)

    deactivate_integration = await client.patch(
        f"/api/v1/integrations/{github_id}",
        headers=admin,
        params=acme_params,
        json={"status": "inactive"},
    )
    assert deactivate_integration.status_code == 200, deactivate_integration.text
    second_run = await client.post(
        f"{base}/workflows/{workflow_id}/runs", headers=admin, params=acme_params
    )
    assert second_run.status_code == 201
    assert second_run.json()["status"] == "completed"
    assert second_run.json()["steps"][0]["message"] == "1 inactive integration(s) found."
    notifications = await _automation_notifications(owner_sessions, org_a)
    bodies = [str(row[1]) for row in notifications if row[0] == "Inactive integration review"]
    assert any("found 1 inactive integration(s)" in body for body in bodies)

    actions = await _audit_actions(owner_sessions, org_a)
    assert "automation.workflow_created" in actions
    assert "automation.workflow_updated" in actions
    assert "automation.run_completed" in actions


async def test_failed_run_retry_and_workflow_state_errors(
    automation_context: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = automation_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = automation_context["phase1"]
    assert isinstance(phase1, dict)
    owner_sessions = automation_context["owner_sessions"]
    assert callable(owner_sessions)
    org_a = phase1["organizations"]["synthetic-acme"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    base = "/api/v1/automations"
    admin_membership_id = phase1["memberships"][("synthetic-acme", "dev-acme-admin")]

    created = await client.post(
        f"{base}/workflows",
        headers=admin,
        params=acme_params,
        json={
            "template_key": "manual-operator-reminder",
            "name": "Synthetic retry demo",
            "recipient_membership_id": str(admin_membership_id),
        },
    )
    assert created.status_code == 201, created.text
    workflow_id = created.json()["id"]

    state = {"fail": True}
    real_create_notification = automation_service.create_notification

    async def flaky_create_notification(session: AsyncSession, **kwargs: object) -> object:
        if state["fail"]:
            raise ValueError("Synthetic notification failure")
        return await real_create_notification(session, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(automation_service, "create_notification", flaky_create_notification)

    failed = await client.post(
        f"{base}/workflows/{workflow_id}/runs", headers=admin, params=acme_params
    )
    assert failed.status_code == 201, failed.text
    first_run = failed.json()
    assert first_run["status"] == "failed"
    assert first_run["attempt"] == 1
    assert first_run["steps_total"] == 1
    assert first_run["steps_succeeded"] == 0
    assert first_run["error_message"] == "Step 1 failed: Synthetic notification failure"
    assert first_run["steps"][0]["status"] == "failed"
    assert "Synthetic notification failure" in first_run["steps"][0]["message"]
    notifications = await _automation_notifications(owner_sessions, org_a)
    assert not any(
        "Automation reminder: Synthetic retry demo" in str(row[0]) for row in notifications
    )

    retry_failed = await client.post(
        f"{base}/runs/{first_run['id']}/retry", headers=admin, params=acme_params
    )
    assert retry_failed.status_code == 201, retry_failed.text
    second_run = retry_failed.json()
    assert second_run["status"] == "failed"
    assert second_run["attempt"] == 2
    assert second_run["trigger"] == "retry"
    assert second_run["retried_from_run_id"] == first_run["id"]

    duplicate_retry = await client.post(
        f"{base}/runs/{first_run['id']}/retry", headers=admin, params=acme_params
    )
    assert duplicate_retry.status_code == 409
    assert duplicate_retry.json()["error"]["code"] == "run_already_retried"

    state["fail"] = False
    retry_ok = await client.post(
        f"{base}/runs/{second_run['id']}/retry", headers=admin, params=acme_params
    )
    assert retry_ok.status_code == 201, retry_ok.text
    third_run = retry_ok.json()
    assert third_run["status"] == "completed"
    assert third_run["attempt"] == 3
    assert third_run["trigger"] == "retry"
    assert third_run["retried_from_run_id"] == second_run["id"]
    assert third_run["steps_succeeded"] == 1
    assert third_run["error_message"] is None
    notifications = await _automation_notifications(owner_sessions, org_a)
    reminder_rows = [
        row for row in notifications if row[0] == "Automation reminder: Synthetic retry demo"
    ]
    assert len(reminder_rows) == 1
    assert "run attempt 3" in str(reminder_rows[0][1])

    retry_completed = await client.post(
        f"{base}/runs/{third_run['id']}/retry", headers=admin, params=acme_params
    )
    assert retry_completed.status_code == 409
    assert retry_completed.json()["error"]["code"] == "run_not_retryable"
    member_retry = await client.post(
        f"{base}/runs/{first_run['id']}/retry", headers=member, params=acme_params
    )
    assert member_retry.status_code == 403

    deactivated = await client.patch(
        f"{base}/workflows/{workflow_id}",
        headers=admin,
        params=acme_params,
        json={"status": "inactive"},
    )
    assert deactivated.status_code == 200
    retry_inactive = await client.post(
        f"{base}/runs/{first_run['id']}/retry", headers=admin, params=acme_params
    )
    assert retry_inactive.status_code == 409
    assert retry_inactive.json()["error"]["code"] == "workflow_inactive"

    actions = await _audit_actions(owner_sessions, org_a)
    assert "automation.run_failed" in actions
    assert "automation.run_completed" in actions


async def test_sync_results_trigger_matching_active_workflows(
    automation_context: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = automation_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = automation_context["phase1"]
    assert isinstance(phase1, dict)
    owner_sessions = automation_context["owner_sessions"]
    assert callable(owner_sessions)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    globex_admin = headers("dev-globex-admin")
    base = "/api/v1/automations"

    async def public_hosts(host: str, port: int) -> list[str]:
        del host, port
        return ["93.184.216.34"]

    state: dict[str, object] = {
        "status": "completed",
        "records_fetched": 7,
        "error_message": None,
    }

    async def fake_rest_sync(
        target: object,
        credentials: dict[str, str],
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        connector: object | None = None,
    ) -> ConnectorSyncOutcome:
        del target, credentials, settings, transport, connector
        status = str(state["status"])
        return ConnectorSyncOutcome(
            mode="live",
            status="completed" if status == "completed" else "failed",
            records_fetched=int(state["records_fetched"]),  # type: ignore[arg-type]
            error_message=(
                str(state["error_message"]) if state["error_message"] is not None else None
            ),
            summary={} if status != "completed" else {"api": "synthetic"},
        )

    monkeypatch.setattr(connectors, "_resolve_hosts", public_hosts)
    monkeypatch.setattr(connectors, "run_rest_sync", fake_rest_sync)

    created_integration = await client.post(
        "/api/v1/integrations",
        headers=admin,
        params=acme_params,
        json={
            "connector_key": "generic-rest",
            "name": "Synthetic REST automation flow",
            "description": "Synthetic live REST integration for workflow triggers.",
            "config": {"base_url": "https://api.synthetic.test", "path": "/v1/records"},
            "credentials": {"bearer_token": "synthetic-rest-token-value"},
        },
    )
    assert created_integration.status_code == 201, created_integration.text
    rest_integration_id = created_integration.json()["id"]

    workflow_specs = (
        ("Synthetic completed any sync", "sync-completion-digest", None),
        ("Synthetic completed rest sync", "sync-completion-digest", rest_integration_id),
        ("Synthetic failed rest sync", "sync-failure-alert", rest_integration_id),
        ("Synthetic inactive completed sync", "sync-completion-digest", rest_integration_id),
    )
    workflow_ids: dict[str, str] = {}
    for name, template_key, integration_id in workflow_specs:
        payload: dict[str, object] = {"template_key": template_key, "name": name}
        if integration_id is not None:
            payload["integration_id"] = integration_id
        response = await client.post(
            f"{base}/workflows", headers=admin, params=acme_params, json=payload
        )
        assert response.status_code == 201, response.text
        workflow_ids[name] = response.json()["id"]
    inactive_update = await client.patch(
        f"{base}/workflows/{workflow_ids['Synthetic inactive completed sync']}",
        headers=admin,
        params=acme_params,
        json={"status": "inactive"},
    )
    assert inactive_update.status_code == 200
    manual_sync_attempt = await client.post(
        f"{base}/workflows/{workflow_ids['Synthetic completed rest sync']}/runs",
        headers=admin,
        params=acme_params,
    )
    assert manual_sync_attempt.status_code == 409
    assert manual_sync_attempt.json()["error"]["code"] == "workflow_not_manual"

    completed_sync = await client.post(
        f"/api/v1/integrations/{rest_integration_id}/syncs", headers=admin, params=acme_params
    )
    assert completed_sync.status_code == 201, completed_sync.text
    assert completed_sync.json()["status"] == "completed"
    assert completed_sync.json()["records_fetched"] == 7

    workflows = await client.get(
        f"{base}/workflows", headers=admin, params={**acme_params, "limit": 100}
    )
    assert workflows.status_code == 200
    by_name = {item["name"]: item for item in workflows.json()["items"]}
    assert by_name["Synthetic completed any sync"]["run_count"] == 1
    assert by_name["Synthetic completed any sync"]["last_run_status"] == "completed"
    assert by_name["Synthetic completed rest sync"]["run_count"] == 1
    assert by_name["Synthetic failed rest sync"]["run_count"] == 0
    assert by_name["Synthetic inactive completed sync"]["run_count"] == 0
    assert by_name["Synthetic sync failure alert"]["run_count"] == 0

    runs = await client.get(f"{base}/runs", headers=admin, params=acme_params)
    assert runs.status_code == 200
    run_items = runs.json()["items"]
    assert runs.json()["total"] == 2
    assert {item["workflow_id"] for item in run_items} == {
        workflow_ids["Synthetic completed any sync"],
        workflow_ids["Synthetic completed rest sync"],
    }
    for item in run_items:
        assert item["trigger"] == "integration_sync"
        assert item["status"] == "completed"
        assert item["steps_succeeded"] == 1
        assert item["trigger_payload"]["integration_id"] == rest_integration_id
        assert item["trigger_payload"]["integration_name"] == "Synthetic REST automation flow"
        assert item["trigger_payload"]["sync_run_id"] == completed_sync.json()["id"]
        assert item["trigger_payload"]["sync_status"] == "completed"
        assert item["trigger_payload"]["records_fetched"] == 7
        assert "synthetic-rest-token-value" not in str(item)

    notifications = await _automation_notifications(owner_sessions, org_a)
    completed_rows = [
        row
        for row in notifications
        if row[0] == "Integration sync completed: Synthetic REST automation flow"
    ]
    assert len(completed_rows) == 2
    assert all("completed with 7 record(s)" in str(row[1]) for row in completed_rows)

    globex_runs = await client.get(f"{base}/runs", headers=globex_admin, params=globex_params)
    assert globex_runs.status_code == 200
    assert globex_runs.json()["total"] == 0
    globex_workflows = await client.get(
        f"{base}/workflows", headers=globex_admin, params=globex_params
    )
    assert globex_workflows.json()["items"][0]["run_count"] == 0

    state.update(
        {
            "status": "failed",
            "records_fetched": 0,
            "error_message": "Synthetic provider unavailable.",
        }
    )
    failed_sync = await client.post(
        f"/api/v1/integrations/{rest_integration_id}/syncs", headers=admin, params=acme_params
    )
    assert failed_sync.status_code == 201, failed_sync.text
    assert failed_sync.json()["status"] == "failed"
    assert failed_sync.json()["error_message"] == "Synthetic provider unavailable."

    workflows = await client.get(
        f"{base}/workflows", headers=admin, params={**acme_params, "limit": 100}
    )
    by_name = {item["name"]: item for item in workflows.json()["items"]}
    assert by_name["Synthetic failed rest sync"]["run_count"] == 1
    assert by_name["Synthetic failed rest sync"]["last_run_status"] == "completed"
    assert by_name["Synthetic completed any sync"]["run_count"] == 1
    assert by_name["Synthetic completed rest sync"]["run_count"] == 1
    assert by_name["Synthetic sync failure alert"]["run_count"] == 0

    failed_runs = await client.get(
        f"{base}/runs",
        headers=admin,
        params={
            **acme_params,
            "workflow_id": workflow_ids["Synthetic failed rest sync"],
        },
    )
    assert failed_runs.status_code == 200
    assert failed_runs.json()["total"] == 1
    trigger_run = failed_runs.json()["items"][0]
    assert trigger_run["status"] == "completed"
    assert trigger_run["trigger"] == "integration_sync"
    assert trigger_run["trigger_payload"]["sync_status"] == "failed"
    assert trigger_run["trigger_payload"]["error_message"] == "Synthetic provider unavailable."
    assert trigger_run["trigger_payload"]["sync_run_id"] == failed_sync.json()["id"]

    notifications = await _automation_notifications(owner_sessions, org_a)
    failed_rows = [
        row
        for row in notifications
        if row[0] == "Integration sync failed: Synthetic REST automation flow"
    ]
    assert len(failed_rows) == 1
    assert "Synthetic provider unavailable." in str(failed_rows[0][1])
    assert "synthetic-rest-token-value" not in str(failed_rows)

    audit_actions = await _audit_actions(owner_sessions, org_a)
    assert "automation.run_completed" in audit_actions
