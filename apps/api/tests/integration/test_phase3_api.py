import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app

pytestmark = pytest.mark.integration


def headers(subject: str, request_id: str | None = None) -> dict[str, str]:
    result = {"X-Dev-User": subject}
    if request_id:
        result["X-Request-ID"] = request_id
    return result


@pytest.fixture
async def rls_client(app_database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        cors_origins="http://allowed.example",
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


@pytest.mark.asyncio
async def test_risk_register_scoring_links_treatments_and_tenant_scope(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    admin_headers = headers("dev-acme-admin")
    member_headers = headers("dev-acme-member")
    auditor_headers = headers("dev-acme-auditor")
    globex_headers = headers("dev-globex-admin")
    member_membership_id = memberships[("synthetic-acme", "dev-acme-member")]
    globex_membership_id = memberships[("synthetic-globex", "dev-globex-member")]
    risk_base = f"/api/v1/organizations/{org_a}/risks"
    globex_risk_base = f"/api/v1/organizations/{org_b}/risks"

    categories_response = await rls_client.get(
        f"/api/v1/organizations/{org_a}/risk-categories", headers=member_headers
    )
    assert categories_response.status_code == 200
    categories = {item["name"]: item["id"] for item in categories_response.json()["items"]}
    assert set(categories) == {"Access and identity", "Operational resilience"}
    access_category_id = categories["Access and identity"]

    register = await rls_client.get(risk_base, headers=member_headers)
    assert register.status_code == 200
    items = register.json()["items"]
    assert [item["risk_code"] for item in items] == ["ACME-RSK-001", "ACME-RSK-002"]
    primary = items[0]
    assert primary["inherent_likelihood"] == 4
    assert primary["inherent_impact"] == 5
    assert primary["inherent_score"] == 20
    assert primary["residual_likelihood"] == 2
    assert primary["residual_impact"] == 4
    assert primary["residual_score"] == 8
    assert primary["scoring_model_version"] == "likelihood-impact-v1"
    assert primary["status"] == "in_treatment"
    assert primary["treatment_option"] == "mitigate"
    assert primary["category"]["name"] == "Access and identity"
    assert primary["owner"]["display_name"] == "Acme Synthetic Administrator"
    assert primary["control_count"] == 2
    assert primary["treatment_count"] == 1
    second = items[1]
    assert second["risk_code"] == "ACME-RSK-002"
    assert second["inherent_score"] == 12
    assert second["residual_score"] == 6
    assert second["control_count"] == 1
    assert second["treatment_count"] == 1

    seeded_detail = await rls_client.get(f"{risk_base}/{primary['id']}", headers=auditor_headers)
    assert seeded_detail.status_code == 200
    detail_body = seeded_detail.json()
    assert [link["control"]["control_code"] for link in detail_body["controls"]] == [
        "ACME-CTL-001",
        "ACME-CTL-002",
    ]
    assert [link["relationship_type"] for link in detail_body["controls"]] == [
        "mitigating",
        "supporting",
    ]
    assert detail_body["treatments"][0]["status"] == "in_progress"
    assert detail_body["treatments"][0]["owner"]["display_name"] == ("Acme Synthetic Administrator")
    assert detail_body["status_history"][0]["from_status"] is None
    assert detail_body["status_history"][0]["to_status"] == "in_treatment"
    assert detail_body["status_history"][0]["source"] == "manual"

    denied_create = await rls_client.post(
        risk_base,
        headers=member_headers,
        json={
            "risk_code": "ACME-RSK-010",
            "title": "Denied risk",
            "risk_statement": "Member cannot create risks.",
            "category_id": access_category_id,
            "inherent_likelihood": 3,
            "inherent_impact": 3,
        },
    )
    assert denied_create.status_code == 403
    assert denied_create.json()["error"]["code"] == "permission_denied"

    invalid_owner = await rls_client.post(
        risk_base,
        headers=admin_headers,
        json={
            "risk_code": "ACME-RSK-010",
            "title": "Invalid owner risk",
            "risk_statement": "Owner must belong to the organization.",
            "category_id": access_category_id,
            "owner_membership_id": str(globex_membership_id),
            "inherent_likelihood": 3,
            "inherent_impact": 3,
        },
    )
    assert invalid_owner.status_code == 422
    assert invalid_owner.json()["error"]["code"] == "validation_error"

    globex_categories = await rls_client.get(
        f"/api/v1/organizations/{org_b}/risk-categories", headers=globex_headers
    )
    assert globex_categories.status_code == 200
    globex_category_id = globex_categories.json()["items"][0]["id"]
    cross_category = await rls_client.post(
        risk_base,
        headers=admin_headers,
        json={
            "risk_code": "ACME-RSK-010",
            "title": "Cross-tenant category risk",
            "risk_statement": "Category must belong to the organization.",
            "category_id": globex_category_id,
            "inherent_likelihood": 3,
            "inherent_impact": 3,
        },
    )
    assert cross_category.status_code == 422

    created = await rls_client.post(
        risk_base,
        headers=headers("dev-acme-admin", "req-risk-create-1"),
        json={
            "risk_code": "acme-rsk-010",
            "title": "Synthetic vendor outage",
            "risk_statement": "A synthetic vendor outage could interrupt a demo service.",
            "cause": "A synthetic vendor has no tested continuity plan.",
            "event": "The synthetic vendor service is unavailable.",
            "consequence": "Demo service delivery is delayed.",
            "category_id": access_category_id,
            "owner_membership_id": str(member_membership_id),
            "treatment_option": "mitigate",
            "status": "assessing",
            "inherent_likelihood": 4,
            "inherent_impact": 4,
            "review_date": "2027-08-31",
        },
    )
    assert created.status_code == 201
    created_body = created.json()
    risk_id = created_body["id"]
    assert created_body["risk_code"] == "ACME-RSK-010"
    assert created_body["inherent_score"] == 16
    assert created_body["residual_score"] is None
    assert created_body["scoring_model_version"] == "likelihood-impact-v1"
    assert created_body["status"] == "assessing"
    assert created_body["owner"]["display_name"] == "Acme Synthetic Member"
    assert created_body["category"]["name"] == "Access and identity"
    assert created_body["status_history"][0]["from_status"] is None
    assert created_body["status_history"][0]["to_status"] == "assessing"
    assert created_body["status_history"][0]["note"] == "Risk created"

    duplicate = await rls_client.post(
        risk_base,
        headers=admin_headers,
        json={
            "risk_code": "ACME-RSK-010",
            "title": "Duplicate risk",
            "risk_statement": "Duplicate risk codes must be rejected.",
            "category_id": access_category_id,
            "inherent_likelihood": 2,
            "inherent_impact": 2,
        },
    )
    assert duplicate.status_code == 409

    updated = await rls_client.patch(
        f"{risk_base}/{risk_id}",
        headers=admin_headers,
        json={
            "inherent_likelihood": 5,
            "inherent_impact": 5,
            "residual_likelihood": 2,
            "residual_impact": 3,
            "treatment_option": "transfer",
            "status": "treatment_planned",
            "status_note": "Treatment selected",
        },
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["inherent_score"] == 25
    assert updated_body["residual_score"] == 6
    assert updated_body["treatment_option"] == "transfer"
    assert updated_body["status"] == "treatment_planned"
    assert updated_body["status_history"][0]["from_status"] == "assessing"
    assert updated_body["status_history"][0]["to_status"] == "treatment_planned"
    assert updated_body["status_history"][0]["note"] == "Treatment selected"

    note_without_change = await rls_client.patch(
        f"{risk_base}/{risk_id}",
        headers=admin_headers,
        json={"status_note": "A note without a status change"},
    )
    assert note_without_change.status_code == 422

    partial_residual = await rls_client.patch(
        f"{risk_base}/{risk_id}",
        headers=admin_headers,
        json={"residual_likelihood": 3},
    )
    assert partial_residual.status_code == 422

    cleared = await rls_client.patch(
        f"{risk_base}/{risk_id}",
        headers=admin_headers,
        json={"residual_likelihood": None, "residual_impact": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["residual_likelihood"] is None
    assert cleared.json()["residual_score"] is None

    acme_controls = await rls_client.get(
        f"/api/v1/organizations/{org_a}/controls", headers=admin_headers
    )
    assert acme_controls.status_code == 200
    controls_by_code = {item["control_code"]: item["id"] for item in acme_controls.json()["items"]}
    access_control_id = controls_by_code["ACME-CTL-001"]
    globex_controls = await rls_client.get(
        f"/api/v1/organizations/{org_b}/controls", headers=globex_headers
    )
    assert globex_controls.status_code == 200
    globex_control_id = globex_controls.json()["items"][0]["id"]

    linked = await rls_client.put(
        f"{risk_base}/{risk_id}/controls/{access_control_id}",
        headers=admin_headers,
        json={"relationship_type": "detective"},
    )
    assert linked.status_code == 200
    linked_body = linked.json()
    assert linked_body["control"]["control_code"] == "ACME-CTL-001"
    assert linked_body["control"]["implementation_status"] == "implemented"
    assert linked_body["relationship_type"] == "detective"

    relinked = await rls_client.put(
        f"{risk_base}/{risk_id}/controls/{access_control_id}",
        headers=admin_headers,
        json={"relationship_type": "mitigating"},
    )
    assert relinked.status_code == 200
    assert relinked.json()["relationship_type"] == "mitigating"

    cross_control = await rls_client.put(
        f"{risk_base}/{risk_id}/controls/{globex_control_id}",
        headers=admin_headers,
        json={"relationship_type": "mitigating"},
    )
    assert cross_control.status_code == 422
    assert cross_control.json()["error"]["code"] == "validation_error"

    denied_link = await rls_client.put(
        f"{risk_base}/{risk_id}/controls/{access_control_id}",
        headers=member_headers,
        json={"relationship_type": "mitigating"},
    )
    assert denied_link.status_code == 403

    detail_with_link = await rls_client.get(f"{risk_base}/{risk_id}", headers=admin_headers)
    assert detail_with_link.status_code == 200
    assert detail_with_link.json()["control_count"] == 1
    assert detail_with_link.json()["controls"][0]["control"]["id"] == access_control_id

    removed = await rls_client.delete(
        f"{risk_base}/{risk_id}/controls/{access_control_id}", headers=admin_headers
    )
    assert removed.status_code == 204
    assert (
        await rls_client.delete(
            f"{risk_base}/{risk_id}/controls/{access_control_id}", headers=admin_headers
        )
    ).status_code == 404
    assert (await rls_client.get(f"{risk_base}/{risk_id}", headers=admin_headers)).json()[
        "control_count"
    ] == 0

    invalid_treatment_owner = await rls_client.post(
        f"{risk_base}/{risk_id}/treatments",
        headers=admin_headers,
        json={
            "treatment_description": "Invalid synthetic treatment owner.",
            "owner_membership_id": str(globex_membership_id),
            "target_date": "2027-07-31",
        },
    )
    assert invalid_treatment_owner.status_code == 422

    denied_treatment = await rls_client.post(
        f"{risk_base}/{risk_id}/treatments",
        headers=member_headers,
        json={
            "treatment_description": "Member cannot create a treatment plan.",
            "owner_membership_id": str(member_membership_id),
            "target_date": "2027-07-31",
        },
    )
    assert denied_treatment.status_code == 403

    treatment_created = await rls_client.post(
        f"{risk_base}/{risk_id}/treatments",
        headers=headers("dev-acme-admin", "req-risk-treatment-1"),
        json={
            "treatment_description": "Agree a synthetic continuity plan with the vendor.",
            "owner_membership_id": str(member_membership_id),
            "target_date": "2027-07-31",
        },
    )
    assert treatment_created.status_code == 201
    treatment_body = treatment_created.json()
    treatment_id = treatment_body["id"]
    assert treatment_body["status"] == "planned"
    assert treatment_body["owner"]["display_name"] == "Acme Synthetic Member"
    assert treatment_body["target_date"] == "2027-07-31"

    treatment_progress = await rls_client.patch(
        f"{risk_base}/{risk_id}/treatments/{treatment_id}",
        headers=admin_headers,
        json={
            "treatment_description": "Agree and test a synthetic vendor continuity plan.",
            "status": "in_progress",
        },
    )
    assert treatment_progress.status_code == 200
    assert treatment_progress.json()["status"] == "in_progress"
    assert treatment_progress.json()["treatment_description"] == (
        "Agree and test a synthetic vendor continuity plan."
    )

    invalid_transition = await rls_client.patch(
        f"{risk_base}/{risk_id}/treatments/{treatment_id}",
        headers=admin_headers,
        json={"status": "planned"},
    )
    assert invalid_transition.status_code == 409
    assert invalid_transition.json()["error"]["code"] == "conflict"

    treatment_completed = await rls_client.patch(
        f"{risk_base}/{risk_id}/treatments/{treatment_id}",
        headers=admin_headers,
        json={"status": "completed"},
    )
    assert treatment_completed.status_code == 200
    assert treatment_completed.json()["status"] == "completed"

    reopening = await rls_client.patch(
        f"{risk_base}/{risk_id}/treatments/{treatment_id}",
        headers=admin_headers,
        json={"status": "in_progress"},
    )
    assert reopening.status_code == 409

    denied_treatment_update = await rls_client.patch(
        f"{risk_base}/{risk_id}/treatments/{treatment_id}",
        headers=member_headers,
        json={"treatment_description": "Member cannot update treatments."},
    )
    assert denied_treatment_update.status_code == 403

    final_detail = await rls_client.get(f"{risk_base}/{risk_id}", headers=admin_headers)
    assert final_detail.status_code == 200
    final_body = final_detail.json()
    assert final_body["treatment_count"] == 1
    assert final_body["treatments"][0]["status"] == "completed"
    assert final_body["controls"] == []

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    assert audit.status_code == 200
    audit_items = audit.json()["items"]
    actions = [item["action"] for item in audit_items]
    assert actions.count("risk.created") == 1
    assert actions.count("risk.updated") == 2
    assert actions.count("risk.control_link_updated") == 2
    assert actions.count("risk.control_unlinked") == 1
    assert actions.count("risk.treatment_created") == 1
    assert actions.count("risk.treatment_updated") == 2
    created_event = next(item for item in audit_items if item["action"] == "risk.created")
    assert created_event["request_id"] == "req-risk-create-1"
    assert created_event["safe_metadata"] == {
        "risk_code": "ACME-RSK-010",
        "initial_status": "assessing",
        "inherent_score": 16,
        "owner_membership_id": str(member_membership_id),
    }

    globex_register = await rls_client.get(globex_risk_base, headers=globex_headers)
    assert globex_register.status_code == 200
    assert [item["risk_code"] for item in globex_register.json()["items"]] == ["GLX-RSK-001"]
    globex_item = globex_register.json()["items"][0]
    assert globex_item["residual_score"] is None
    assert (
        await rls_client.get(f"{risk_base}/{risk_id}", headers=globex_headers)
    ).status_code == 403
    cross_tenant_create = await rls_client.post(
        risk_base,
        headers=globex_headers,
        json={
            "risk_code": "GLX-RSK-010",
            "title": "Cross-tenant create",
            "risk_statement": "Globex cannot create an Acme risk.",
            "category_id": access_category_id,
            "inherent_likelihood": 2,
            "inherent_impact": 2,
        },
    )
    assert cross_tenant_create.status_code == 403
    assert cross_tenant_create.json()["error"]["code"] == "tenant_access_denied"

    missing = await rls_client.get(f"{risk_base}/{uuid.uuid4()}", headers=admin_headers)
    assert missing.status_code == 404
