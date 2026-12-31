"""PostgreSQL integration tests for Phase 6 dashboard, drill-down and CSV exports."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.identity.models import (
    MembershipRole,
    OrganizationMembership,
    Permission,
    Role,
    RolePermission,
    User,
)
from app.modules.organizations.models import Organization

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def reporting_context(
    app_database_url: str, phase1_data: dict[str, object], tmp_path: Path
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
        yield {"client": client, "phase1": phase1_data}
    await application.state.engine.dispose()


@pytest.mark.asyncio
async def test_dashboard_drilldowns_permissions_and_csv_exports(
    reporting_context: dict[str, object],
) -> None:
    client = reporting_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = reporting_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    globex_id = phase1["organizations"]["synthetic-globex"]
    memberships = phase1["memberships"]
    member_id = str(memberships[("synthetic-acme", "dev-acme-member")])
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    today = datetime.now(UTC).date()

    # The default Member role cannot read reports.
    assert (await client.get(f"{base}/reports/dashboard", headers=member)).status_code == 403
    assert (
        await client.get(f"{base}/reports/metric-definitions", headers=member)
    ).status_code == 403
    assert (
        await client.get(f"{base}/reports/exports/controls.csv", headers=member)
    ).status_code == 403
    assert (
        await client.get(f"{base}/reports/drilldown?category=controls&filter=all", headers=member)
    ).status_code == 403

    # Relative records exercise overdue and upcoming items without changing seed dates.
    overdue_action = await client.post(
        f"{base}/actions",
        headers=admin,
        json={
            "action_code": "ACT-OVERDUE",
            "title": "Synthetic overdue action",
            "description": "Synthetic overdue action for reporting tests.",
            "owner_membership_id": member_id,
            "priority": "high",
            "due_date": (today - timedelta(days=3)).isoformat(),
        },
    )
    assert overdue_action.status_code == 201, overdue_action.text
    due_soon_action = await client.post(
        f"{base}/actions",
        headers=admin,
        json={
            "action_code": "ACT-SOON",
            "title": "Synthetic upcoming action",
            "description": "Synthetic upcoming action for reporting tests.",
            "owner_membership_id": member_id,
            "priority": "medium",
            "due_date": (today + timedelta(days=5)).isoformat(),
        },
    )
    assert due_soon_action.status_code == 201, due_soon_action.text
    overdue_evidence = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={
            "title": "Synthetic overdue evidence",
            "owner_membership_id": member_id,
            "review_due_on": (today - timedelta(days=2)).isoformat(),
        },
    )
    assert overdue_evidence.status_code == 201, overdue_evidence.text
    upcoming_document = await client.post(
        f"{base}/documents",
        headers=admin,
        json={
            "document_code": "DOC-SOON",
            "title": "Synthetic upcoming document",
            "document_type": "policy",
            "owner_membership_id": member_id,
            "review_due_on": (today + timedelta(days=10)).isoformat(),
        },
    )
    assert upcoming_document.status_code == 201, upcoming_document.text

    risks_response = await client.get(f"{base}/risks", headers=admin)
    assert risks_response.status_code == 200
    seed_risk_id = next(
        item["id"] for item in risks_response.json()["items"] if item["risk_code"] == "ACME-RSK-001"
    )
    for label, days_overdue in (("one", 1), ("two", 5)):
        treatment = await client.post(
            f"{base}/risks/{seed_risk_id}/treatments",
            headers=admin,
            json={
                "treatment_description": f"Synthetic overdue treatment {label}",
                "owner_membership_id": member_id,
                "target_date": (today - timedelta(days=days_overdue)).isoformat(),
                "status": "planned",
            },
        )
        assert treatment.status_code == 201, treatment.text

    dashboard_response = await client.get(f"{base}/reports/dashboard?window_days=30", headers=admin)
    assert dashboard_response.status_code == 200, dashboard_response.text
    dashboard = dashboard_response.json()
    assert dashboard["window_days"] == 30
    assert dashboard["as_of_date"] == today.isoformat()

    controls = dashboard["controls"]
    assert controls["total"] == 2
    assert controls["by_status"] == {
        "not_assessed": 1,
        "planned": 0,
        "in_progress": 0,
        "implemented": 1,
        "not_applicable": 0,
        "needs_improvement": 0,
    }
    assert controls["implemented"] == 1
    assert controls["not_assessed"] == 1
    assert controls["implementation_rate_percent"] == 50.0
    assert controls["assessment_coverage_percent"] == 50.0
    # Unknown/not assessed controls are never counted as compliant.
    assert controls["implemented"] < controls["total"]

    risks = dashboard["risks"]
    assert risks["total"] == 2
    assert risks["open"] == 2
    assert risks["high_residual"] == 0
    assert risks["unscored_residual"] == 0
    assert risks["overdue_treatments"] == 2
    assert risks["by_status"]["in_treatment"] == 1
    assert risks["by_status"]["treatment_planned"] == 1

    assert dashboard["evidence"]["total"] == 1
    assert dashboard["evidence"]["overdue_reviews"] == 1
    assert dashboard["documents"]["total"] == 1
    assert dashboard["documents"]["upcoming_reviews"] == 1

    audits = dashboard["audits"]
    assert audits["total"] == 1
    assert audits["by_status"]["in_progress"] == 1
    assert audits["audit_controls_total"] == 2
    assert audits["controls_passed"] == 1
    assert audits["controls_failed"] == 1
    assert audits["controls_not_tested"] == 0
    assert audits["test_pass_rate_percent"] == 50.0
    assert audits["findings_total"] == 1
    assert audits["open_findings"] == 1
    assert audits["overdue_findings"] == 0
    assert audits["open_findings_by_severity"] == {
        "low": 0,
        "medium": 0,
        "high": 1,
        "critical": 0,
    }
    assert audits["actions_total"] == 3
    assert audits["open_actions"] == 3
    assert audits["overdue_actions"] == 1
    assert audits["due_soon_actions"] == 1
    assert audits["actions_by_status"]["open"] == 3
    assert audits["actions_by_status"]["pending_approval"] == 0

    approvals = dashboard["approvals"]
    assert approvals == {
        "audit_plans_pending": 0,
        "action_closures_pending": 0,
        "risk_acceptances_pending": 0,
        "total_pending": 0,
    }
    assert dashboard["soa"] == {
        "total": 3,
        "applicable": 2,
        "not_applicable": 1,
        "not_assessed": 0,
        "approved": 2,
        "approval_rate_percent": 66.7,
    }
    assert dashboard["remediation"] == {
        "total": 0,
        "open": 0,
        "overdue_open": 0,
        "resolved": 0,
    }

    overdue_items = dashboard["overdue_items"]
    overdue_action_items = [item for item in overdue_items if item["kind"] == "action"]
    assert [item["code"] for item in overdue_action_items] == ["ACT-OVERDUE"]
    assert overdue_action_items[0]["days_until_due"] == -3
    assert overdue_action_items[0]["href"] == "/actions"
    assert any(item["kind"] == "evidence" for item in overdue_items)
    upcoming_items = dashboard["upcoming_items"]
    assert {item["code"] for item in upcoming_items if item["kind"] == "action"} == {"ACT-SOON"}
    assert {item["code"] for item in upcoming_items if item["kind"] == "document"} == {"DOC-SOON"}
    assert all(
        item["days_until_due"] is not None and item["days_until_due"] >= 0
        for item in upcoming_items
    )
    assert dashboard["recent_activity"]
    assert dashboard["recent_activity"][0]["actor_display_name"]
    assert all(event["action"] != "auth.login_succeeded" for event in dashboard["recent_activity"])

    # The 7-day window includes the +5-day action and the +10-day document is outside it.
    narrow = await client.get(f"{base}/reports/dashboard?window_days=7", headers=auditor)
    assert narrow.status_code == 200
    narrow_body = narrow.json()
    assert narrow_body["window_days"] == 7
    assert narrow_body["audits"]["due_soon_actions"] == 1
    assert {item["kind"] for item in narrow_body["upcoming_items"]} == {"action"}
    for invalid_window in (6, 91):
        assert (
            await client.get(
                f"{base}/reports/dashboard?window_days={invalid_window}", headers=admin
            )
        ).status_code == 422

    # Drill-downs return the records behind the metrics.
    async def drilldown(category: str, filter_name: str, user: dict[str, str] = admin) -> dict:
        response = await client.get(
            f"{base}/reports/drilldown?category={category}&filter={filter_name}&window_days=30",
            headers=user,
        )
        assert response.status_code == 200, response.text
        return response.json()

    implemented = await drilldown("controls", "implemented")
    assert [item["code"] for item in implemented["items"]] == ["ACME-CTL-001"]
    assert implemented["total"] == 1
    not_assessed = await drilldown("controls", "not_assessed")
    assert [item["code"] for item in not_assessed["items"]] == ["ACME-CTL-002"]
    assert not_assessed["items"][0]["href"] == "/controls"
    assert (await drilldown("controls", "needs_improvement"))["items"] == []
    assert (await drilldown("risks", "open"))["total"] == 2
    overdue_treatments = await drilldown("risks", "overdue_treatments")
    assert overdue_treatments["total"] == 2
    assert len(overdue_treatments["items"]) == 2
    assert {item["title"] for item in overdue_treatments["items"]} == {
        "Synthetic overdue treatment one",
        "Synthetic overdue treatment two",
    }
    assert all(item["code"].startswith("ACME-RSK-001 / ") for item in overdue_treatments["items"])

    categories = await client.get(f"{base}/risk-categories", headers=admin)
    assert categories.status_code == 200
    category_id = categories.json()["items"][0]["id"]
    for code, residual in (("RSK-HIGH", (4, 4)), ("RSK-UNSCORED", None)):
        payload: dict[str, object] = {
            "risk_code": code,
            "title": f"Synthetic {code}",
            "risk_statement": "Synthetic risk statement for reporting tests.",
            "category_id": category_id,
            "owner_membership_id": member_id,
            "inherent_likelihood": 4,
            "inherent_impact": 4,
        }
        if residual is not None:
            payload["residual_likelihood"], payload["residual_impact"] = residual
        created_risk = await client.post(f"{base}/risks", headers=admin, json=payload)
        assert created_risk.status_code == 201, created_risk.text

    high_residual = await drilldown("risks", "high_residual")
    assert high_residual["total"] == 1
    assert [item["code"] for item in high_residual["items"]] == ["RSK-HIGH"]
    unscored_residual = await drilldown("risks", "unscored_residual")
    assert unscored_residual["total"] == 1
    assert [item["code"] for item in unscored_residual["items"]] == ["RSK-UNSCORED"]
    risk_dashboard = (await client.get(f"{base}/reports/dashboard", headers=admin)).json()
    assert risk_dashboard["risks"]["total"] == 4
    assert risk_dashboard["risks"]["open"] == 4
    assert risk_dashboard["risks"]["high_residual"] == 1
    assert risk_dashboard["risks"]["unscored_residual"] == 1
    assert risk_dashboard["risks"]["overdue_treatments"] == 2
    evidence_overdue = await drilldown("evidence", "overdue_review")
    assert [item["title"] for item in evidence_overdue["items"]] == ["Synthetic overdue evidence"]
    documents_upcoming = await drilldown("documents", "upcoming_review")
    assert [item["code"] for item in documents_upcoming["items"]] == ["DOC-SOON"]
    findings_open = await drilldown("findings", "open")
    assert [item["code"] for item in findings_open["items"]] == ["ACME-FND-001"]
    findings_high = await drilldown("findings", "open_high_critical")
    assert [item["code"] for item in findings_high["items"]] == ["ACME-FND-001"]
    assert (await drilldown("audits", "in_progress"))["total"] == 1
    audit_controls_failed = await drilldown("audit_controls", "failed")
    assert audit_controls_failed["items"][0]["code"] == "ACME-AUD-001 / ACME-CTL-002"
    assert (await drilldown("audit_controls", "tested"))["total"] == 2
    overdue_actions = await drilldown("actions", "overdue")
    assert [item["code"] for item in overdue_actions["items"]] == ["ACT-OVERDUE"]
    due_soon_actions = await drilldown("actions", "due_soon")
    assert [item["code"] for item in due_soon_actions["items"]] == ["ACT-SOON"]
    assert (await drilldown("actions", "open"))["total"] == 3
    assert (await drilldown("actions", "open", auditor))["total"] == 3

    bad_filter = await client.get(
        f"{base}/reports/drilldown?category=controls&filter=high_residual", headers=admin
    )
    assert bad_filter.status_code == 422
    bad_category = await client.get(
        f"{base}/reports/drilldown?category=unknown&filter=all", headers=admin
    )
    assert bad_category.status_code == 422

    definitions_response = await client.get(f"{base}/reports/metric-definitions", headers=auditor)
    assert definitions_response.status_code == 200
    definitions = {item["key"]: item for item in definitions_response.json()["items"]}
    assert {
        "controls_total",
        "controls_not_assessed",
        "control_implementation_rate",
        "risks_unscored_residual",
        "audit_test_pass_rate",
        "actions_overdue",
        "approvals_pending",
        "action_closures_pending",
        "soa_entries_total",
        "soa_approval_rate",
        "remediation_escalations_open",
    } <= set(definitions)
    control_rate_notes = definitions["control_implementation_rate"]["notes"].lower()
    assert "not assessed" in control_rate_notes
    assert "never counted as compliant" in control_rate_notes
    assert all(item["formula"] and item["source"] for item in definitions.values())

    # CSV exports apply the same tenant scope and record an audited event.
    exports = {
        "controls": ("Control code,Title", "ACME-CTL-001"),
        "risks": ("Risk code,Title", "ACME-RSK-001"),
        "evidence": ("Reference,Title", "Synthetic overdue evidence"),
        "documents": ("Document code,Title", "DOC-SOON"),
        "audits": ("Audit code,Title", "ACME-AUD-001"),
        "audit_controls": ("Audit code,Control code", "ACME-CTL-002"),
        "findings": ("Finding code,Audit code", "ACME-FND-001"),
        "actions": ("Action code,Title", "ACT-OVERDUE"),
    }
    for name, (header_prefix, expected_text) in exports.items():
        response = await client.get(f"{base}/reports/exports/{name}.csv", headers=auditor)
        assert response.status_code == 200, f"{name}: {response.text}"
        assert response.headers["content-type"].startswith("text/csv")
        assert (
            f'filename="grc-nexus-{name}-synthetic-demo.csv"'
            in response.headers["content-disposition"]
        )
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-data-classification"] == "synthetic-demo"
        assert response.headers["x-content-type-options"] == "nosniff"
        lines = response.text.splitlines()
        assert lines[0].startswith(header_prefix), f"{name}: {lines[0]}"
        assert expected_text in response.text, name

    events = await client.get(f"{base}/audit-events", headers=admin)
    assert events.status_code == 200
    export_events = [item for item in events.json()["items"] if item["action"] == "report.exported"]
    assert len(export_events) == len(exports)
    assert export_events[0]["entity_type"] == "report"
    assert export_events[0]["safe_metadata"]["report"] == "actions"
    assert export_events[0]["safe_metadata"]["row_count"] == 3
    assert "window_days" not in export_events[0]["safe_metadata"]

    refreshed = await client.get(f"{base}/reports/dashboard", headers=admin)
    assert refreshed.json()["recent_activity"][0]["action"] == "report.exported"

    # A custom role with report.read but not report.export can view but cannot export.
    role_response = await client.post(
        f"{base}/roles",
        headers=admin,
        json={
            "name": "Report Viewer",
            "description": "Synthetic read-only reporting role.",
            "permission_codes": ["organization.read", "report.read"],
        },
    )
    assert role_response.status_code == 201, role_response.text
    role_id = role_response.json()["id"]
    assigned = await client.put(
        f"{base}/memberships/{member_id}/roles",
        headers=admin,
        json={"role_ids": [role_id]},
    )
    assert assigned.status_code == 200, assigned.text
    viewer_dashboard = await client.get(f"{base}/reports/dashboard", headers=member)
    assert viewer_dashboard.status_code == 200
    # Recent audit activity needs audit.read; the report-only role receives no events.
    assert viewer_dashboard.json()["recent_activity"] == []
    assert (
        await client.get(f"{base}/reports/drilldown?category=actions&filter=all", headers=member)
    ).status_code == 200
    assert (
        await client.get(f"{base}/reports/metric-definitions", headers=member)
    ).status_code == 200
    denied_export = await client.get(f"{base}/reports/exports/controls.csv", headers=member)
    assert denied_export.status_code == 403

    # Cross-tenant requests fail closed.
    cross_globex = await client.get(
        f"/api/v1/organizations/{globex_id}/reports/dashboard", headers=admin
    )
    assert cross_globex.status_code == 403
    assert cross_globex.json()["error"]["code"] == "tenant_access_denied"
    cross_acme = await client.get(f"{base}/reports/dashboard", headers=globex_admin)
    assert cross_acme.status_code == 403
    assert (
        await client.get(
            f"/api/v1/organizations/{globex_id}/reports/dashboard",
            headers=headers("dev-globex-member"),
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_reporting_tenant_isolation_for_seeded_globex(
    reporting_context: dict[str, object],
) -> None:
    client = reporting_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = reporting_context["phase1"]
    assert isinstance(phase1, dict)
    globex_id = phase1["organizations"]["synthetic-globex"]
    base = f"/api/v1/organizations/{globex_id}"
    globex_admin = headers("dev-globex-admin")

    response = await client.get(f"{base}/reports/dashboard", headers=globex_admin)
    assert response.status_code == 200, response.text
    dashboard = response.json()
    assert dashboard["controls"]["total"] == 1
    assert dashboard["controls"]["implemented"] == 0
    assert dashboard["controls"]["implementation_rate_percent"] == 0.0
    assert dashboard["risks"]["total"] == 1
    assert dashboard["risks"]["open"] == 1
    assert dashboard["risks"]["unscored_residual"] == 1
    assert dashboard["risks"]["high_residual"] == 0
    assert dashboard["audits"]["total"] == 1
    assert dashboard["audits"]["by_status"]["planned"] == 1
    assert dashboard["audits"]["audit_controls_total"] == 1
    assert dashboard["audits"]["controls_not_tested"] == 1
    assert dashboard["audits"]["test_pass_rate_percent"] is None
    assert dashboard["audits"]["actions_total"] == 0
    assert dashboard["evidence"]["total"] == 0
    assert dashboard["documents"]["total"] == 0

    controls = await client.get(
        f"{base}/reports/drilldown?category=controls&filter=all", headers=globex_admin
    )
    assert controls.status_code == 200
    assert [item["code"] for item in controls.json()["items"]] == ["GLX-CTL-001"]
    actions = await client.get(
        f"{base}/reports/drilldown?category=actions&filter=all", headers=globex_admin
    )
    assert actions.json()["items"] == []
    findings = await client.get(
        f"{base}/reports/drilldown?category=findings&filter=all", headers=globex_admin
    )
    assert findings.json()["items"] == []

    export = await client.get(f"{base}/reports/exports/controls.csv", headers=globex_admin)
    assert export.status_code == 200
    assert "GLX-CTL-001" in export.text
    assert "ACME-CTL-001" not in export.text


@pytest.mark.asyncio
async def test_empty_tenant_dashboard_and_export_are_graceful(
    reporting_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = reporting_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    organization_id = uuid.uuid4()
    user_id = uuid.uuid4()
    membership_id = uuid.uuid4()
    role_id = uuid.uuid4()

    async with owner_session_factory() as session:
        permissions = {
            permission.code: permission
            for permission in (
                await session.scalars(
                    select(Permission).where(Permission.code.in_(("report.read", "report.export")))
                )
            ).all()
        }
        assert set(permissions) == {"report.read", "report.export"}
        session.add(
            Organization(
                id=organization_id,
                name="Synthetic Empty",
                slug=f"synthetic-empty-{organization_id.hex[:8]}",
                status="active",
                timezone="UTC",
                default_locale="en",
            )
        )
        session.add(
            User(
                id=user_id,
                identity_provider_subject="dev-empty-admin",
                email=f"empty-{organization_id.hex[:8]}@synthetic-empty.test",
                display_name="Empty Synthetic Administrator",
                status="active",
            )
        )
        await session.flush()
        session.add(
            OrganizationMembership(
                id=membership_id,
                tenant_id=organization_id,
                user_id=user_id,
                status="active",
            )
        )
        session.add(
            Role(
                id=role_id,
                tenant_id=organization_id,
                name="Organization Administrator",
                description="Synthetic empty tenant administrator.",
                scope_type="organization",
            )
        )
        await session.flush()
        for permission in permissions.values():
            session.add(
                RolePermission(
                    tenant_id=organization_id,
                    role_id=role_id,
                    permission_id=permission.id,
                )
            )
        session.add(
            MembershipRole(
                tenant_id=organization_id,
                membership_id=membership_id,
                role_id=role_id,
            )
        )
        await session.commit()

    base = f"/api/v1/organizations/{organization_id}"
    admin = headers("dev-empty-admin")
    response = await client.get(f"{base}/reports/dashboard", headers=admin)
    assert response.status_code == 200, response.text
    dashboard = response.json()
    assert dashboard["controls"]["total"] == 0
    assert dashboard["controls"]["implementation_rate_percent"] is None
    assert dashboard["controls"]["assessment_coverage_percent"] is None
    assert dashboard["risks"]["total"] == 0
    assert dashboard["evidence"]["total"] == 0
    assert dashboard["documents"]["total"] == 0
    assert dashboard["audits"]["total"] == 0
    assert dashboard["audits"]["test_pass_rate_percent"] is None
    assert dashboard["overdue_items"] == []
    assert dashboard["upcoming_items"] == []
    assert dashboard["recent_activity"] == []

    drilldown = await client.get(
        f"{base}/reports/drilldown?category=actions&filter=all", headers=admin
    )
    assert drilldown.status_code == 200
    assert drilldown.json()["total"] == 0
    assert drilldown.json()["items"] == []

    export = await client.get(f"{base}/reports/exports/controls.csv", headers=admin)
    assert export.status_code == 200
    assert len(export.text.splitlines()) == 1
    assert export.text.startswith("Control code,Title")

    definitions = await client.get(f"{base}/reports/metric-definitions", headers=admin)
    assert definitions.status_code == 200
    assert definitions.json()["items"]
