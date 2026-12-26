"""PostgreSQL integration tests for privacy operations."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def privacy_context(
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
            "phase1": phase1_data,
            "owner_sessions": owner_sessions,
        }
    await owner_engine.dispose()
    await application.state.engine.dispose()


def _activity_payload(code: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "activity_code": code,
        "name": "Synthetic analytics",
        "purpose": "Synthetic product usage analytics.",
        "lawful_basis": "legitimate_interests",
        "controller_role": "controller",
        "special_category_data": False,
        "data_subject_categories": "Synthetic website visitors",
        "personal_data_categories": "Usage events and IP address",
        "systems": "Synthetic analytics platform",
        "retention_period": "14 months",
        "transfer_mechanism": None,
        "status": "draft",
    }
    payload.update(overrides)
    return payload


def _dpia_payload(activity_id: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "processing_activity_id": activity_id,
        "title": "Synthetic analytics DPIA",
        "status": "pending_dpo",
        "screening_outcome": "required",
        "risk_rating": "medium",
        "necessity_assessment": "Synthetic necessity assessment.",
        "risk_description": "Synthetic risk description.",
        "mitigation_measures": "Synthetic mitigation measures.",
        "residual_risk_rating": "low",
    }
    payload.update(overrides)
    return payload


async def test_privacy_demo_data_permissions_and_tenant_scope(
    privacy_context: dict[str, object],
) -> None:
    client = privacy_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = privacy_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    missing_org = await client.get("/api/v1/privacy/processing-activities", headers=admin)
    assert missing_org.status_code == 422
    forbidden_org = await client.get(
        "/api/v1/privacy/processing-activities", headers=admin, params=globex_params
    )
    assert forbidden_org.status_code == 403

    activities = await client.get(
        "/api/v1/privacy/processing-activities", headers=member, params=acme_params
    )
    assert activities.status_code == 200, activities.text
    body = activities.json()
    assert body["total"] == 2
    by_code = {item["activity_code"]: item for item in body["items"]}
    hr = by_code["HR-PROC-001"]
    assert hr["special_category_data"] is True
    assert hr["lawful_basis"] == "contract"
    assert hr["dpia_count"] == 1
    assert hr["owner"]["email"].endswith("@synthetic-acme.test")
    assert by_code["CUST-PROC-001"]["dpia_count"] == 0

    dpias = await client.get("/api/v1/privacy/dpias", headers=auditor, params=acme_params)
    assert dpias.status_code == 200, dpias.text
    dpia_items = dpias.json()["items"]
    assert len(dpia_items) == 1
    assert dpia_items[0]["activity_code"] == "HR-PROC-001"
    assert dpia_items[0]["status"] == "pending_dpo"
    assert dpia_items[0]["dpo_opinion"] is None

    dsrs = await client.get(
        "/api/v1/privacy/data-subject-requests", headers=member, params=acme_params
    )
    assert dsrs.status_code == 200, dsrs.text
    dsr_items = dsrs.json()["items"]
    assert len(dsr_items) == 1
    assert dsr_items[0]["request_code"] == "DSR-2026-001"
    assert dsr_items[0]["received_at"] == "2026-12-10"
    assert dsr_items[0]["due_at"] == "2027-01-09"
    assert dsr_items[0]["overdue"] is (datetime.now(UTC).date() > date(2027, 1, 9))
    assert dsr_items[0]["activity_code"] == "HR-PROC-001"

    denied = await client.post(
        "/api/v1/privacy/processing-activities",
        headers=member,
        params=acme_params,
        json=_activity_payload("DENY-001"),
    )
    assert denied.status_code == 403
    denied_dpia = await client.post(
        "/api/v1/privacy/dpias",
        headers=auditor,
        params=acme_params,
        json=_dpia_payload(hr["id"]),
    )
    assert denied_dpia.status_code == 403

    globex_activities = await client.get(
        "/api/v1/privacy/processing-activities", headers=globex_admin, params=globex_params
    )
    assert [item["activity_code"] for item in globex_activities.json()["items"]] == ["MKT-PROC-001"]
    globex_dsrs = await client.get(
        "/api/v1/privacy/data-subject-requests", headers=globex_admin, params=globex_params
    )
    assert globex_dsrs.json()["total"] == 0
    cross_tenant = await client.get(
        f"/api/v1/privacy/data-subject-requests/{dsr_items[0]['id']}",
        headers=globex_admin,
        params=globex_params,
    )
    assert cross_tenant.status_code == 404
    cross_activity = await client.get(
        f"/api/v1/privacy/processing-activities/{hr['id']}",
        headers=globex_admin,
        params=globex_params,
    )
    assert cross_activity.status_code == 404


async def test_processing_activity_crud_validation_and_audit(
    privacy_context: dict[str, object],
) -> None:
    client = privacy_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = privacy_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")

    memberships = await client.get(f"/api/v1/organizations/{org_a}/memberships", headers=admin)
    assert memberships.status_code == 200, memberships.text
    user_ids = {str(value) for value in phase1["users"].values()}
    owner = next(item for item in memberships.json()["items"] if str(item["user_id"]) in user_ids)
    globex_memberships = await client.get(
        f"/api/v1/organizations/{org_b}/memberships", headers=headers("dev-globex-admin")
    )
    foreign_owner = globex_memberships.json()["items"][0]["id"]

    bad_owner = await client.post(
        "/api/v1/privacy/processing-activities",
        headers=admin,
        params=acme_params,
        json=_activity_payload("BAD-OWNER", owner_membership_id=foreign_owner),
    )
    assert bad_owner.status_code == 422
    bad_vendor = await client.post(
        "/api/v1/privacy/processing-activities",
        headers=admin,
        params=acme_params,
        json=_activity_payload("BAD-VENDOR", vendor_id="00000000-0000-0000-0000-000000000009"),
    )
    assert bad_vendor.status_code == 422

    created = await client.post(
        "/api/v1/privacy/processing-activities",
        headers=admin,
        params=acme_params,
        json=_activity_payload(
            " new-proc-001 ",
            owner_membership_id=owner["id"],
            last_reviewed_at="2026-12-01",
            next_review_at="2027-12-01",
        ),
    )
    assert created.status_code == 201, created.text
    activity = created.json()
    assert activity["activity_code"] == "NEW-PROC-001"
    assert activity["owner"]["id"] == owner["id"]
    assert activity["status"] == "draft"
    activity_id = activity["id"]

    duplicate = await client.post(
        "/api/v1/privacy/processing-activities",
        headers=admin,
        params=acme_params,
        json=_activity_payload("NEW-PROC-001"),
    )
    assert duplicate.status_code == 409

    bad_dates = await client.patch(
        f"/api/v1/privacy/processing-activities/{activity_id}",
        headers=admin,
        params=acme_params,
        json={"last_reviewed_at": "2026-12-20", "next_review_at": "2026-12-01"},
    )
    assert bad_dates.status_code == 422
    null_name = await client.patch(
        f"/api/v1/privacy/processing-activities/{activity_id}",
        headers=admin,
        params=acme_params,
        json={"name": None},
    )
    assert null_name.status_code == 422

    updated = await client.patch(
        f"/api/v1/privacy/processing-activities/{activity_id}",
        headers=admin,
        params=acme_params,
        json={
            "status": "active",
            "lawful_basis": "consent",
            "last_reviewed_at": "2026-12-20",
            "next_review_at": "2027-12-20",
            "transfer_mechanism": "  ",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "active"
    assert updated.json()["lawful_basis"] == "consent"
    assert updated.json()["transfer_mechanism"] is None

    filtered = await client.get(
        "/api/v1/privacy/processing-activities",
        headers=admin,
        params={**acme_params, "status": "active", "search": "analytics"},
    )
    assert [item["id"] for item in filtered.json()["items"]] == [activity_id]

    owner_sessions = privacy_context["owner_sessions"]
    assert isinstance(owner_sessions, async_sessionmaker)
    async with owner_sessions() as session:
        assert isinstance(session, AsyncSession)
        actions = (
            (
                await session.execute(
                    text(
                        "SELECT action FROM audit_events "
                        "WHERE entity_id = :entity_id ORDER BY occurred_at"
                    ),
                    {"entity_id": activity_id},
                )
            )
            .scalars()
            .all()
        )
    assert set(actions) == {
        "privacy.processing_activity_created",
        "privacy.processing_activity_updated",
    }


async def test_dpia_and_data_subject_request_workflows(
    privacy_context: dict[str, object],
) -> None:
    client = privacy_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = privacy_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")

    activities = await client.get(
        "/api/v1/privacy/processing-activities", headers=admin, params=acme_params
    )
    hr = next(item for item in activities.json()["items"] if item["activity_code"] == "HR-PROC-001")

    approval_without_opinion = await client.post(
        "/api/v1/privacy/dpias",
        headers=admin,
        params=acme_params,
        json=_dpia_payload(hr["id"], status="approved"),
    )
    assert approval_without_opinion.status_code == 422
    assert (
        approval_without_opinion.json()["error"]["message"]
        == "A DPO opinion is required to approve or reject a DPIA."
    )

    created_dpia = await client.post(
        "/api/v1/privacy/dpias",
        headers=admin,
        params=acme_params,
        json=_dpia_payload(hr["id"]),
    )
    assert created_dpia.status_code == 201, created_dpia.text
    dpia = created_dpia.json()
    assert dpia["status"] == "pending_dpo"

    pending_with_opinion = await client.post(
        "/api/v1/privacy/dpias",
        headers=admin,
        params=acme_params,
        json=_dpia_payload(
            hr["id"],
            title="Synthetic DPIA with draft advice",
            dpo_opinion="Synthetic draft DPO advice recorded while pending.",
        ),
    )
    assert pending_with_opinion.status_code == 201, pending_with_opinion.text
    assert pending_with_opinion.json()["status"] == "pending_dpo"
    assert pending_with_opinion.json()["dpo_opinion"].startswith("Synthetic draft DPO advice")

    blocked = await client.patch(
        f"/api/v1/privacy/dpias/{dpia['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "approved"},
    )
    assert blocked.status_code == 422
    assert (
        blocked.json()["error"]["message"]
        == "A DPO opinion is required to approve or reject a DPIA."
    )

    approved = await client.patch(
        f"/api/v1/privacy/dpias/{dpia['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "approved", "dpo_opinion": "Synthetic DPO advice for demonstration."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["dpo_opinion"].startswith("Synthetic DPO advice")

    dsr_payload = {
        "request_code": "dsr-2026-002",
        "request_type": "erasure",
        "requester_name": "Synthetic Data Subject B",
        "identity_verified": False,
        "received_at": "2026-01-01",
        "processing_activity_id": hr["id"],
    }
    created_dsr = await client.post(
        "/api/v1/privacy/data-subject-requests",
        headers=admin,
        params=acme_params,
        json=dsr_payload,
    )
    assert created_dsr.status_code == 201, created_dsr.text
    dsr = created_dsr.json()
    assert dsr["request_code"] == "DSR-2026-002"
    assert dsr["received_at"] == "2026-01-01"
    assert dsr["due_at"] == "2026-01-31"
    assert dsr["overdue"] is True
    assert dsr["status"] == "received"

    duplicate = await client.post(
        "/api/v1/privacy/data-subject-requests",
        headers=admin,
        params=acme_params,
        json=dsr_payload,
    )
    assert duplicate.status_code == 409

    complete_without_summary = await client.patch(
        f"/api/v1/privacy/data-subject-requests/{dsr['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "completed", "identity_verified": True},
    )
    assert complete_without_summary.status_code == 422

    completed = await client.patch(
        f"/api/v1/privacy/data-subject-requests/{dsr['id']}",
        headers=admin,
        params=acme_params,
        json={
            "status": "completed",
            "identity_verified": True,
            "resolution_summary": "Synthetic erasure executed across demo systems.",
        },
    )
    assert completed.status_code == 200, completed.text
    completed_body = completed.json()
    assert completed_body["status"] == "completed"
    assert completed_body["completed_at"] is not None
    assert completed_body["overdue"] is False
    completed_at = completed_body["completed_at"]

    amended_completed = await client.patch(
        f"/api/v1/privacy/data-subject-requests/{dsr['id']}",
        headers=admin,
        params=acme_params,
        json={"resolution_summary": "Synthetic erasure executed and verified."},
    )
    assert amended_completed.status_code == 200, amended_completed.text
    assert amended_completed.json()["completed_at"] == completed_at

    reopened = await client.patch(
        f"/api/v1/privacy/data-subject-requests/{dsr['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "in_progress"},
    )
    assert reopened.status_code == 200
    assert reopened.json()["completed_at"] is None
    assert reopened.json()["overdue"] is True

    overdue_list = await client.get(
        "/api/v1/privacy/data-subject-requests",
        headers=admin,
        params={**acme_params, "status": "in_progress"},
    )
    assert {item["request_code"] for item in overdue_list.json()["items"]} == {
        "DSR-2026-001",
        "DSR-2026-002",
    }

    bad_activity = await client.post(
        "/api/v1/privacy/dpias",
        headers=admin,
        params=acme_params,
        json=_dpia_payload("00000000-0000-0000-0000-000000000009"),
    )
    assert bad_activity.status_code == 404
    invalid_activity_code = await client.post(
        "/api/v1/privacy/processing-activities",
        headers=admin,
        params=acme_params,
        json=_activity_payload("A/"),
    )
    assert invalid_activity_code.status_code == 422
    invalid_dsr_code = await client.post(
        "/api/v1/privacy/data-subject-requests",
        headers=admin,
        params=acme_params,
        json={**dsr_payload, "request_code": "D/1"},
    )
    assert invalid_dsr_code.status_code == 422

    custom_deadline = await client.post(
        "/api/v1/privacy/data-subject-requests",
        headers=admin,
        params=acme_params,
        json={
            **dsr_payload,
            "request_code": "DSR-2026-045",
            "received_at": "2026-12-10",
            "due_days": 45,
        },
    )
    assert custom_deadline.status_code == 201, custom_deadline.text
    assert custom_deadline.json()["due_at"] == "2027-01-24"


async def test_privacy_breach_transfer_and_consent_registers(
    privacy_context: dict[str, object],
) -> None:
    client = privacy_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = privacy_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    activities = await client.get(
        "/api/v1/privacy/processing-activities", headers=admin, params=acme_params
    )
    hr = next(item for item in activities.json()["items"] if item["activity_code"] == "HR-PROC-001")

    forbidden_breach = await client.post(
        "/api/v1/privacy/breaches",
        headers=member,
        params=acme_params,
        json={
            "breach_code": "BR-2026-001",
            "title": "Synthetic lost device",
            "description": "Synthetic incident description.",
            "discovered_at": "2026-12-20T09:00:00Z",
            "risk_level": "high",
            "affected_data_categories": "Synthetic contact details",
        },
    )
    assert forbidden_breach.status_code == 403

    breach_payload = {
        "breach_code": " br-2026-001 ",
        "title": "Synthetic lost device",
        "description": "Synthetic incident description.",
        "discovered_at": "2026-12-20T09:00:00Z",
        "occurred_at": "2026-12-19T18:00:00Z",
        "risk_level": "high",
        "status": "assessing",
        "supervisory_notification_required": True,
        "notification_due_at": "2026-12-23T09:00:00Z",
        "affected_data_categories": "Synthetic contact details",
        "affected_individuals_estimate": 12,
    }
    created_breach = await client.post(
        "/api/v1/privacy/breaches", headers=admin, params=acme_params, json=breach_payload
    )
    assert created_breach.status_code == 201, created_breach.text
    breach = created_breach.json()
    assert breach["breach_code"] == "BR-2026-001"
    assert breach["status"] == "assessing"
    assert breach["risk_level"] == "high"
    breach_id = breach["id"]

    duplicate_breach = await client.post(
        "/api/v1/privacy/breaches", headers=admin, params=acme_params, json=breach_payload
    )
    assert duplicate_breach.status_code == 409

    missing_notice = await client.patch(
        f"/api/v1/privacy/breaches/{breach_id}",
        headers=admin,
        params=acme_params,
        json={"status": "notified"},
    )
    assert missing_notice.status_code == 422
    assert "supervisory notification date" in missing_notice.json()["error"]["message"]

    notified = await client.patch(
        f"/api/v1/privacy/breaches/{breach_id}",
        headers=admin,
        params=acme_params,
        json={"status": "notified", "supervisory_notified_at": "2026-12-22T10:00:00Z"},
    )
    assert notified.status_code == 200, notified.text
    assert notified.json()["status"] == "notified"
    assert notified.json()["supervisory_notified_at"] is not None

    bad_occurred = await client.patch(
        f"/api/v1/privacy/breaches/{breach_id}",
        headers=admin,
        params=acme_params,
        json={"occurred_at": "2026-12-21T09:00:00Z"},
    )
    assert bad_occurred.status_code == 422
    invalid_code = await client.post(
        "/api/v1/privacy/breaches",
        headers=admin,
        params=acme_params,
        json={**breach_payload, "breach_code": "BR/1"},
    )
    assert invalid_code.status_code == 422
    cross_breach = await client.get(
        f"/api/v1/privacy/breaches/{breach_id}", headers=globex_admin, params=globex_params
    )
    assert cross_breach.status_code == 404
    breach_list = await client.get("/api/v1/privacy/breaches", headers=member, params=acme_params)
    assert breach_list.status_code == 200
    assert [item["breach_code"] for item in breach_list.json()["items"]] == ["BR-2026-001"]

    transfer_payload = {
        "transfer_code": " tr-2026-001 ",
        "recipient_name": "Synthetic Payroll Cloud",
        "recipient_country": "US",
        "mechanism": "scc",
        "tia_summary": "Synthetic transfer impact assessment.",
        "safeguard_reference": "Synthetic SCC reference",
        "processing_activity_id": hr["id"],
    }
    created_transfer = await client.post(
        "/api/v1/privacy/transfers", headers=admin, params=acme_params, json=transfer_payload
    )
    assert created_transfer.status_code == 201, created_transfer.text
    transfer = created_transfer.json()
    assert transfer["transfer_code"] == "TR-2026-001"
    assert transfer["activity_code"] == "HR-PROC-001"
    assert transfer["status"] == "draft"
    duplicate_transfer = await client.post(
        "/api/v1/privacy/transfers", headers=admin, params=acme_params, json=transfer_payload
    )
    assert duplicate_transfer.status_code == 409
    activated_transfer = await client.patch(
        f"/api/v1/privacy/transfers/{transfer['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "active"},
    )
    assert activated_transfer.status_code == 200, activated_transfer.text
    assert activated_transfer.json()["status"] == "active"
    bad_transfer = await client.post(
        "/api/v1/privacy/transfers",
        headers=admin,
        params=acme_params,
        json={**transfer_payload, "transfer_code": "TR-2026-002", "mechanism": "unknown"},
    )
    assert bad_transfer.status_code == 422
    bad_transfer_activity = await client.post(
        "/api/v1/privacy/transfers",
        headers=admin,
        params=acme_params,
        json={
            **transfer_payload,
            "transfer_code": "TR-2026-003",
            "processing_activity_id": "00000000-0000-0000-0000-000000000009",
        },
    )
    assert bad_transfer_activity.status_code == 404
    cross_transfer = await client.get(
        f"/api/v1/privacy/transfers/{transfer['id']}", headers=globex_admin, params=globex_params
    )
    assert cross_transfer.status_code == 404

    consent_payload = {
        "consent_code": " con-2026-001 ",
        "subject_reference": "subject-pseudonym-001",
        "purpose": "Synthetic analytics consent.",
        "lawful_basis": "consent",
        "processing_activity_id": hr["id"],
        "granted_at": "2026-01-01",
    }
    created_consent = await client.post(
        "/api/v1/privacy/consents", headers=admin, params=acme_params, json=consent_payload
    )
    assert created_consent.status_code == 201, created_consent.text
    consent = created_consent.json()
    assert consent["consent_code"] == "CON-2026-001"
    assert consent["status"] == "active"
    duplicate_consent = await client.post(
        "/api/v1/privacy/consents", headers=admin, params=acme_params, json=consent_payload
    )
    assert duplicate_consent.status_code == 409
    withdrawal_without_date = await client.patch(
        f"/api/v1/privacy/consents/{consent['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "withdrawn"},
    )
    assert withdrawal_without_date.status_code == 422
    withdrawn = await client.patch(
        f"/api/v1/privacy/consents/{consent['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "withdrawn", "withdrawn_at": "2026-02-01"},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "withdrawn"
    active_with_date = await client.patch(
        f"/api/v1/privacy/consents/{consent['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "active"},
    )
    assert active_with_date.status_code == 422
    bad_consent_date = await client.patch(
        f"/api/v1/privacy/consents/{consent['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "withdrawn", "withdrawn_at": "2025-12-01"},
    )
    assert bad_consent_date.status_code == 422
    cross_consent = await client.get(
        f"/api/v1/privacy/consents/{consent['id']}", headers=globex_admin, params=globex_params
    )
    assert cross_consent.status_code == 404
    consent_list = await client.get(
        "/api/v1/privacy/consents",
        headers=member,
        params={**acme_params, "status": "withdrawn"},
    )
    assert consent_list.status_code == 200
    assert [item["consent_code"] for item in consent_list.json()["items"]] == ["CON-2026-001"]

    owner_sessions = privacy_context["owner_sessions"]
    assert isinstance(owner_sessions, async_sessionmaker)
    async with owner_sessions() as session:
        actions = (
            (
                await session.execute(
                    text("SELECT action FROM audit_events WHERE tenant_id = :tenant_id"),
                    {"tenant_id": org_a},
                )
            )
            .scalars()
            .all()
        )
    assert {
        "privacy.breach_created",
        "privacy.breach_updated",
        "privacy.transfer_created",
        "privacy.transfer_updated",
        "privacy.consent_created",
        "privacy.consent_updated",
    }.issubset(set(actions))
