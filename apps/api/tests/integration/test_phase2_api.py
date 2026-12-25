import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.isms.models import Requirement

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
async def test_framework_catalog_shows_source_version_and_tenant_scope(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    assert isinstance(organizations, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]

    frameworks = await rls_client.get(
        f"/api/v1/organizations/{org_a}/frameworks", headers=headers("dev-acme-member")
    )
    assert frameworks.status_code == 200
    items = frameworks.json()["items"]
    assert {item["code"] for item in items} == {"synthetic-baseline", "synthetic-cloud"}
    baseline = next(item for item in items if item["code"] == "synthetic-baseline")
    assert baseline["publisher"] == "GRC Nexus Synthetic Catalog"
    assert baseline["version"] == "2026.1"
    assert baseline["source_url"] == "https://example.test/synthetic-baseline"
    assert "No copyrighted standard text" in baseline["license_notes"]
    assert baseline["requirement_count"] == 4

    requirements = await rls_client.get(
        f"/api/v1/organizations/{org_a}/requirements",
        headers=headers("dev-acme-member"),
    )
    assert requirements.status_code == 200
    req_items = requirements.json()["items"]
    assert len(req_items) == 6
    gov = next(item for item in req_items if item["requirement_code"] == "GOV-01")
    assert gov["framework_code"] == "synthetic-baseline"
    assert gov["framework_version"] == "2026.1"
    assert gov["source_reference"] == "Synthetic baseline 2026.1, requirement GOV-01"

    cross_tenant = await rls_client.get(
        f"/api/v1/organizations/{org_b}/frameworks", headers=headers("dev-acme-admin")
    )
    assert cross_tenant.status_code == 403
    assert cross_tenant.json()["error"]["code"] == "tenant_access_denied"


@pytest.mark.asyncio
async def test_control_create_owner_mapping_assessment_and_history(
    rls_client: httpx.AsyncClient,
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    organizations = phase1_data["organizations"]
    memberships = phase1_data["memberships"]
    frameworks = phase1_data["frameworks"]
    requirements = phase1_data["requirements"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    assert isinstance(frameworks, dict)
    assert isinstance(requirements, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    member_membership_id = memberships[("synthetic-acme", "dev-acme-member")]
    globex_membership_id = memberships[("synthetic-globex", "dev-globex-member")]
    admin_headers = headers("dev-acme-admin")
    control_base = f"/api/v1/organizations/{org_a}/controls"
    requirements_base = f"/api/v1/organizations/{org_a}/requirements"

    denied = await rls_client.post(
        control_base,
        headers=headers("dev-acme-member"),
        json={"control_code": "ACME-CTL-010", "title": "Denied control"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"

    invalid_owner = await rls_client.post(
        control_base,
        headers=admin_headers,
        json={
            "control_code": "ACME-CTL-010",
            "title": "Invalid owner control",
            "owner_membership_id": str(globex_membership_id),
        },
    )
    assert invalid_owner.status_code == 422
    assert invalid_owner.json()["error"]["code"] == "validation_error"

    created = await rls_client.post(
        control_base,
        headers=admin_headers,
        json={
            "control_code": "acme-ctl-010",
            "title": "Privileged access review",
            "description": "Review synthetic privileged accounts each quarter.",
            "control_domain": "Access management",
            "control_type": "Preventive",
            "owner_membership_id": str(member_membership_id),
            "review_date": "2027-06-30",
        },
    )
    assert created.status_code == 201
    created_body = created.json()
    control_id = created_body["id"]
    assert created_body["control_code"] == "ACME-CTL-010"
    assert created_body["implementation_status"] == "not_assessed"
    assert created_body["owner"]["id"] == str(member_membership_id)
    assert created_body["owner"]["display_name"] == "Acme Synthetic Member"
    assert created_body["status_history"][0]["from_status"] is None
    assert created_body["status_history"][0]["to_status"] == "not_assessed"

    duplicate = await rls_client.post(
        control_base,
        headers=admin_headers,
        json={"control_code": "ACME-CTL-010", "title": "Duplicate control"},
    )
    assert duplicate.status_code == 409

    for requirement_code, mapping_type, rationale in (
        ("GOV-01", "direct", "Defines accountability for access reviews."),
        ("IAM-01", "partial", "Partially supports the identity access requirement."),
    ):
        requirement_id = requirements[requirement_code]
        mapped = await rls_client.put(
            f"{control_base}/{control_id}/requirements/{requirement_id}",
            headers=admin_headers,
            json={
                "mapping_type": mapping_type,
                "rationale": rationale,
                "confidence": "high",
                "review_status": "reviewed",
                "source_reference": f"Synthetic assessment note for {requirement_code}",
            },
        )
        assert mapped.status_code == 200
        mapping = mapped.json()
        assert mapping["requirement"]["requirement_code"] == requirement_code
        assert mapping["mapping_type"] == mapping_type
        assert mapping["review_status"] == "reviewed"
        assert mapping["reviewed_by"]["id"] == str(
            memberships[("synthetic-acme", "dev-acme-admin")]
        )

    async with owner_session_factory() as owner_session:
        owner_session.add(
            Requirement(
                id=uuid.uuid4(),
                tenant_id=org_b,
                framework_id=frameworks["synthetic-baseline"],
                requirement_code="GLX-ONLY",
                title="Globex only requirement",
                description_or_summary="Tenant-local synthetic requirement.",
                source_reference="Synthetic Globex only",
                status="active",
            )
        )
        await owner_session.commit()

    globex_requirement = await rls_client.get(
        requirements_base,
        headers=admin_headers,
    )
    assert "GLX-ONLY" not in {
        item["requirement_code"] for item in globex_requirement.json()["items"]
    }
    async with owner_session_factory() as owner_session:
        globex_requirement_id = await owner_session.scalar(
            select(Requirement.id).where(Requirement.requirement_code == "GLX-ONLY")
        )
    assert globex_requirement_id is not None
    cross_requirement = await rls_client.put(
        f"{control_base}/{control_id}/requirements/{globex_requirement_id}",
        headers=admin_headers,
        json={
            "mapping_type": "direct",
            "rationale": "Should not be visible across tenants.",
            "confidence": "low",
            "review_status": "unreviewed",
        },
    )
    assert cross_requirement.status_code == 422
    assert cross_requirement.json()["error"]["code"] == "validation_error"

    preserved = await rls_client.patch(
        f"{control_base}/{control_id}",
        headers=admin_headers,
        json={"implementation_status": "implemented", "status_note": "Initial implementation"},
    )
    assert preserved.status_code == 200
    assert preserved.json()["implementation_status"] == "implemented"
    assert preserved.json()["status_history"][0]["from_status"] == "not_assessed"
    assert preserved.json()["status_history"][0]["to_status"] == "implemented"
    assert preserved.json()["status_history"][0]["source"] == "manual"

    note_without_change = await rls_client.patch(
        f"{control_base}/{control_id}",
        headers=admin_headers,
        json={"status_note": "A note without a status change"},
    )
    assert note_without_change.status_code == 422
    assert note_without_change.json()["error"]["code"] == "validation_error"

    assessed = await rls_client.post(
        f"{control_base}/{control_id}/assessments",
        headers=admin_headers,
        json={
            "assessment_date": "2027-01-15",
            "result": "needs_improvement",
            "scope": "Synthetic quarterly review",
            "notes": "Access review evidence needs a clearer approver.",
            "next_review_date": "2027-04-15",
        },
    )
    assert assessed.status_code == 201
    assessment = assessed.json()
    assert assessment["result"] == "needs_improvement"
    assert assessment["assessor"]["id"] == str(memberships[("synthetic-acme", "dev-acme-admin")])

    detail = await rls_client.get(f"{control_base}/{control_id}", headers=admin_headers)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["implementation_status"] == "needs_improvement"
    assert detail_body["review_date"] == "2027-04-15"
    assert len(detail_body["mappings"]) == 2
    assert len(detail_body["assessments"]) == 1
    status_history = detail_body["status_history"]
    assert len(status_history) == 3
    assert status_history[0]["source"] == "assessment"
    assert status_history[0]["from_status"] == "implemented"
    assert status_history[0]["to_status"] == "needs_improvement"

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    actions = [item["action"] for item in audit.json()["items"]]
    assert actions.count("control.created") == 1
    assert actions.count("control.mapping_updated") == 2
    assert actions.count("control.updated") == 1
    assert actions.count("control.assessment_recorded") == 1

    globex_controls = await rls_client.get(
        f"/api/v1/organizations/{org_b}/controls", headers=headers("dev-globex-admin")
    )
    assert globex_controls.status_code == 200
    assert [item["control_code"] for item in globex_controls.json()["items"]] == ["GLX-CTL-001"]
    assert (
        await rls_client.get(f"{control_base}/{control_id}", headers=headers("dev-globex-admin"))
    ).status_code == 403
    assert (
        await rls_client.post(
            f"{control_base}/{control_id}/assessments",
            headers=headers("dev-acme-auditor"),
            json={
                "assessment_date": "2027-01-15",
                "result": "implemented",
                "scope": "Auditor cannot assess",
            },
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_soa_entries_update_export_and_permissions(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    requirements = phase1_data["requirements"]
    assert isinstance(organizations, dict)
    assert isinstance(requirements, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    admin_headers = headers("dev-acme-admin")

    soa = await rls_client.get(
        f"/api/v1/organizations/{org_a}/soa", headers=headers("dev-acme-member")
    )
    assert soa.status_code == 200
    item_by_code = {item["requirement"]["requirement_code"]: item for item in soa.json()["items"]}
    assert set(item_by_code) == {"GOV-01", "IAM-01", "OPS-01", "INC-01", "CLD-01", "CLD-02"}
    assert item_by_code["GOV-01"]["applicability"] == "applicable"
    assert item_by_code["GOV-01"]["approval_status"] == "approved"
    assert item_by_code["GOV-01"]["approved_by"]["display_name"] == "Acme Synthetic Administrator"
    assert [control["control_code"] for control in item_by_code["GOV-01"]["mapped_controls"]] == [
        "ACME-CTL-001"
    ]
    assert item_by_code["CLD-02"]["applicability"] == "not_assessed"
    assert item_by_code["CLD-02"]["approval_status"] == "draft"
    assert item_by_code["CLD-02"]["mapped_controls"] == []

    update = await rls_client.put(
        f"/api/v1/organizations/{org_a}/soa/{requirements['OPS-01']}",
        headers=admin_headers,
        json={
            "applicability": "applicable",
            "rationale": "Synthetic rationale: backup monitoring applies to the demo organization.",
            "approval_status": "approved",
        },
    )
    assert update.status_code == 200
    updated = update.json()
    assert updated["applicability"] == "applicable"
    assert updated["approval_status"] == "approved"
    assert updated["approved_by"]["display_name"] == "Acme Synthetic Administrator"
    assert updated["approved_at"] is not None

    missing_rationale = await rls_client.put(
        f"/api/v1/organizations/{org_a}/soa/{requirements['INC-01']}",
        headers=admin_headers,
        json={"applicability": "applicable", "approval_status": "approved"},
    )
    assert missing_rationale.status_code == 422

    denied_update = await rls_client.put(
        f"/api/v1/organizations/{org_a}/soa/{requirements['INC-01']}",
        headers=headers("dev-acme-auditor"),
        json={
            "applicability": "applicable",
            "rationale": "Auditor cannot update.",
            "approval_status": "draft",
        },
    )
    assert denied_update.status_code == 403

    export = await rls_client.get(
        f"/api/v1/organizations/{org_a}/soa/export", headers=headers("dev-acme-auditor")
    )
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/csv")
    assert (
        export.headers["content-disposition"]
        == 'attachment; filename="statement-of-applicability.csv"'
    )
    lines = export.text.splitlines()
    assert lines[0].startswith("Framework code,Framework name,Framework version")
    assert any("GOV-01" in line and "ACME-CTL-001 (implemented)" in line for line in lines)
    assert any("OPS-01" in line and "applicable" in line for line in lines)

    denied_export = await rls_client.get(
        f"/api/v1/organizations/{org_a}/soa/export", headers=headers("dev-acme-member")
    )
    assert denied_export.status_code == 403

    globex_soa = await rls_client.get(
        f"/api/v1/organizations/{org_b}/soa", headers=headers("dev-globex-admin")
    )
    assert globex_soa.status_code == 200
    globex_by_code = {
        item["requirement"]["requirement_code"]: item for item in globex_soa.json()["items"]
    }
    assert globex_by_code["GOV-01"]["applicability"] == "not_assessed"
    assert globex_by_code["INC-01"]["applicability"] == "applicable"
    assert globex_by_code["INC-01"]["approval_status"] == "draft"

    audit = await rls_client.get(
        f"/api/v1/organizations/{org_a}/audit-events", headers=admin_headers
    )
    actions = [item["action"] for item in audit.json()["items"]]
    assert "soa.updated" in actions
    assert "soa.exported" in actions
