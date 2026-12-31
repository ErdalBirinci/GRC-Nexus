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
    assert {item["code"] for item in items} == {
        "gdpr-obligations",
        "iso-27001-2022",
        "kvkk-obligations",
        "nis2-obligations",
        "synthetic-baseline",
        "synthetic-cloud",
    }
    iso = next(item for item in items if item["code"] == "iso-27001-2022")
    assert iso["publisher"] == "ISO/IEC"
    assert iso["version"] == "2022"
    assert iso["requirement_count"] == 116
    assert "titles only" in iso["license_notes"].lower()
    baseline = next(item for item in items if item["code"] == "synthetic-baseline")
    assert baseline["publisher"] == "GRC Nexus Synthetic Catalog"
    assert baseline["version"] == "2026.1"
    assert baseline["source_url"] == "https://example.test/synthetic-baseline"
    assert "No copyrighted standard text" in baseline["license_notes"]
    assert baseline["requirement_count"] == 4

    frameworks_map = phase1_data["frameworks"]
    assert isinstance(frameworks_map, dict)
    requirements = await rls_client.get(
        f"/api/v1/organizations/{org_a}/requirements",
        headers=headers("dev-acme-member"),
        params={"framework_id": str(frameworks_map["iso-27001-2022"])},
    )
    assert requirements.status_code == 200
    assert requirements.json()["total"] == 116
    req_items = requirements.json()["items"]
    assert len(req_items) == 25
    assert all(item["framework_code"] == "iso-27001-2022" for item in req_items)
    annex_response = await rls_client.get(
        f"/api/v1/organizations/{org_a}/requirements",
        headers=headers("dev-acme-member"),
        params={"q": "A.5.1"},
    )
    assert annex_response.status_code == 200
    annex = next(
        item for item in annex_response.json()["items"] if item["requirement_code"] == "A.5.1"
    )
    assert annex["framework_code"] == "iso-27001-2022"
    assert annex["title"] == "Policies for information security"
    assert annex["source_reference"] == "ISO/IEC 27001:2022, Annex A, A.5.1"
    gov_response = await rls_client.get(
        f"/api/v1/organizations/{org_a}/requirements",
        headers=headers("dev-acme-member"),
        params={"q": "GOV-01"},
    )
    assert gov_response.status_code == 200
    gov = next(
        item for item in gov_response.json()["items"] if item["requirement_code"] == "GOV-01"
    )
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
    frameworks = phase1_data["frameworks"]
    assert isinstance(organizations, dict)
    assert isinstance(requirements, dict)
    assert isinstance(frameworks, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    admin_headers = headers("dev-acme-admin")

    all_soa = await rls_client.get(
        f"/api/v1/organizations/{org_a}/soa", headers=headers("dev-acme-member")
    )
    assert all_soa.status_code == 200
    assert all_soa.json()["total"] == 146
    first_soa = all_soa.json()["items"][0]
    assert first_soa["requirement"]["requirement_code"] == "GDPR-ART25"
    assert first_soa["requirement"]["framework_code"] == "gdpr-obligations"
    assert first_soa["requirement"]["framework_version"] == "2016/679"
    assert first_soa["applicability"] == "not_assessed"
    assert first_soa["approval_status"] == "draft"

    soa = await rls_client.get(
        f"/api/v1/organizations/{org_a}/soa",
        headers=headers("dev-acme-member"),
        params={"framework_id": str(frameworks["synthetic-baseline"])},
    )
    assert soa.status_code == 200
    item_by_code = {item["requirement"]["requirement_code"]: item for item in soa.json()["items"]}
    assert set(item_by_code) == {"GOV-01", "IAM-01", "OPS-01", "INC-01"}
    assert item_by_code["GOV-01"]["applicability"] == "applicable"
    assert item_by_code["GOV-01"]["approval_status"] == "approved"
    assert item_by_code["GOV-01"]["approved_by"]["display_name"] == "Acme Synthetic Administrator"
    assert [control["control_code"] for control in item_by_code["GOV-01"]["mapped_controls"]] == [
        "ACME-CTL-001"
    ]

    cloud_soa = await rls_client.get(
        f"/api/v1/organizations/{org_a}/soa",
        headers=headers("dev-acme-member"),
        params={"framework_id": str(frameworks["synthetic-cloud"])},
    )
    assert cloud_soa.status_code == 200
    cloud_by_code = {
        item["requirement"]["requirement_code"]: item for item in cloud_soa.json()["items"]
    }
    assert cloud_by_code["CLD-02"]["applicability"] == "not_assessed"
    assert cloud_by_code["CLD-02"]["approval_status"] == "draft"
    assert cloud_by_code["CLD-02"]["mapped_controls"] == []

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
        f"/api/v1/organizations/{org_b}/soa",
        headers=headers("dev-globex-admin"),
        params={"framework_id": str(frameworks["synthetic-baseline"])},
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


@pytest.mark.asyncio
async def test_controls_search_filter_and_pagination(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    memberships = phase1_data["memberships"]
    assert isinstance(organizations, dict)
    assert isinstance(memberships, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    admin_headers = headers("dev-acme-admin")
    control_base = f"/api/v1/organizations/{org_a}/controls"
    admin_membership_id = memberships[("synthetic-acme", "dev-acme-admin")]
    member_membership_id = memberships[("synthetic-acme", "dev-acme-member")]

    for payload in (
        {
            "control_code": "ACME-CTL-011",
            "title": "Synthetic network filtering",
            "description": "Filter synthetic network traffic at the demo boundary.",
            "control_domain": "Network",
            "owner_membership_id": str(member_membership_id),
            "implementation_status": "planned",
        },
        {
            "control_code": "ACME-CTL-012",
            "title": "100% synthetic coverage review",
            "description": "Review synthetic coverage samples.",
            "control_domain": "Assurance",
            "owner_membership_id": str(admin_membership_id),
            "implementation_status": "implemented",
        },
        {
            "control_code": "ACME-CTL-013",
            "title": "Synthetic vendor filter review",
            "description": "Review synthetic vendor records.",
            "control_domain": "Third party",
            "owner_membership_id": str(member_membership_id),
            "implementation_status": "planned",
        },
    ):
        created = await rls_client.post(control_base, headers=admin_headers, json=payload)
        assert created.status_code == 201

    first_page = await rls_client.get(
        control_base,
        headers=headers("dev-acme-member"),
        params={"page": 1, "page_size": 2},
    )
    assert first_page.status_code == 200
    first_body = first_page.json()
    assert first_body["total"] == 5
    assert first_body["page"] == 1
    assert first_body["page_size"] == 2
    assert [item["control_code"] for item in first_body["items"]] == [
        "ACME-CTL-001",
        "ACME-CTL-002",
    ]

    second_page = await rls_client.get(
        control_base, headers=headers("dev-acme-member"), params={"page": 2, "page_size": 2}
    )
    assert second_page.status_code == 200
    assert [item["control_code"] for item in second_page.json()["items"]] == [
        "ACME-CTL-011",
        "ACME-CTL-012",
    ]

    third_page = await rls_client.get(
        control_base, headers=headers("dev-acme-member"), params={"page": 3, "page_size": 2}
    )
    assert third_page.status_code == 200
    assert [item["control_code"] for item in third_page.json()["items"]] == ["ACME-CTL-013"]
    assert third_page.json()["total"] == 5

    beyond_last = await rls_client.get(
        control_base, headers=headers("dev-acme-member"), params={"page": 4, "page_size": 2}
    )
    assert beyond_last.status_code == 200
    assert beyond_last.json()["items"] == []
    assert beyond_last.json()["total"] == 5

    search = await rls_client.get(
        control_base, headers=headers("dev-acme-member"), params={"q": "  NETWORK  "}
    )
    assert search.status_code == 200
    search_body = search.json()
    assert search_body["total"] == 1
    assert [item["control_code"] for item in search_body["items"]] == ["ACME-CTL-011"]

    literal_percent = await rls_client.get(
        control_base, headers=headers("dev-acme-member"), params={"q": "%"}
    )
    assert literal_percent.status_code == 200
    assert literal_percent.json()["total"] == 1
    assert literal_percent.json()["items"][0]["control_code"] == "ACME-CTL-012"

    literal_underscore = await rls_client.get(
        control_base, headers=headers("dev-acme-member"), params={"q": "_"}
    )
    assert literal_underscore.status_code == 200
    assert literal_underscore.json()["total"] == 0

    by_status = await rls_client.get(
        control_base,
        headers=headers("dev-acme-member"),
        params={"implementation_status": "planned"},
    )
    assert by_status.status_code == 200
    assert by_status.json()["total"] == 2
    assert [item["control_code"] for item in by_status.json()["items"]] == [
        "ACME-CTL-011",
        "ACME-CTL-013",
    ]

    by_owner = await rls_client.get(
        control_base,
        headers=headers("dev-acme-member"),
        params={"owner_membership_id": str(member_membership_id)},
    )
    assert by_owner.status_code == 200
    assert by_owner.json()["total"] == 3
    assert [item["control_code"] for item in by_owner.json()["items"]] == [
        "ACME-CTL-002",
        "ACME-CTL-011",
        "ACME-CTL-013",
    ]

    combined = await rls_client.get(
        control_base,
        headers=headers("dev-acme-member"),
        params={
            "q": "network",
            "implementation_status": "planned",
            "owner_membership_id": str(member_membership_id),
        },
    )
    assert combined.status_code == 200
    assert combined.json()["total"] == 1
    assert combined.json()["items"][0]["control_code"] == "ACME-CTL-011"

    for invalid_params in (
        {"page": 0},
        {"page_size": 101},
        {"implementation_status": "unknown"},
        {"owner_membership_id": "not-a-uuid"},
    ):
        invalid = await rls_client.get(
            control_base, headers=headers("dev-acme-member"), params=invalid_params
        )
        assert invalid.status_code == 422

    globex_results = await rls_client.get(
        f"/api/v1/organizations/{org_b}/controls",
        headers=headers("dev-globex-admin"),
        params={"q": "network"},
    )
    assert globex_results.status_code == 200
    assert globex_results.json()["total"] == 0
    assert globex_results.json()["items"] == []


@pytest.mark.asyncio
async def test_requirements_and_soa_search_filter_and_pagination(
    rls_client: httpx.AsyncClient, phase1_data: dict[str, object]
) -> None:
    organizations = phase1_data["organizations"]
    frameworks = phase1_data["frameworks"]
    assert isinstance(organizations, dict)
    assert isinstance(frameworks, dict)
    org_a = organizations["synthetic-acme"]
    org_b = organizations["synthetic-globex"]
    requirements_base = f"/api/v1/organizations/{org_a}/requirements"
    soa_base = f"/api/v1/organizations/{org_a}/soa"
    baseline_id = frameworks["synthetic-baseline"]
    cloud_id = frameworks["synthetic-cloud"]

    requirement_page = await rls_client.get(
        requirements_base,
        headers=headers("dev-acme-member"),
        params={"framework_id": str(baseline_id), "page": 2, "page_size": 2},
    )
    assert requirement_page.status_code == 200
    requirement_body = requirement_page.json()
    assert requirement_body["total"] == 4
    assert requirement_body["page"] == 2
    assert requirement_body["page_size"] == 2
    assert [item["requirement_code"] for item in requirement_body["items"]] == [
        "INC-01",
        "OPS-01",
    ]

    requirement_search = await rls_client.get(
        requirements_base,
        headers=headers("dev-acme-member"),
        params={"q": "access reviews"},
    )
    assert requirement_search.status_code == 200
    assert requirement_search.json()["total"] == 1
    assert requirement_search.json()["items"][0]["requirement_code"] == "IAM-01"

    requirement_framework = await rls_client.get(
        requirements_base,
        headers=headers("dev-acme-member"),
        params={"framework_id": str(baseline_id)},
    )
    assert requirement_framework.status_code == 200
    assert requirement_framework.json()["total"] == 4

    requirement_combined = await rls_client.get(
        requirements_base,
        headers=headers("dev-acme-member"),
        params={"framework_id": str(cloud_id), "q": "logging"},
    )
    assert requirement_combined.status_code == 200
    assert requirement_combined.json()["total"] == 1
    assert requirement_combined.json()["items"][0]["requirement_code"] == "CLD-02"

    for invalid_params in ({"page": 0}, {"page_size": 0}):
        invalid = await rls_client.get(
            requirements_base, headers=headers("dev-acme-member"), params=invalid_params
        )
        assert invalid.status_code == 422

    soa_page = await rls_client.get(
        soa_base,
        headers=headers("dev-acme-member"),
        params={"framework_id": str(baseline_id), "page": 2, "page_size": 2},
    )
    assert soa_page.status_code == 200
    soa_body = soa_page.json()
    assert soa_body["total"] == 4
    assert soa_body["page"] == 2
    assert soa_body["page_size"] == 2
    assert [item["requirement"]["requirement_code"] for item in soa_body["items"]] == [
        "INC-01",
        "OPS-01",
    ]

    soa_search = await rls_client.get(
        soa_base, headers=headers("dev-acme-member"), params={"q": "access logging"}
    )
    assert soa_search.status_code == 200
    assert soa_search.json()["total"] == 1
    assert soa_search.json()["items"][0]["requirement"]["requirement_code"] == "CLD-02"

    soa_applicable = await rls_client.get(
        soa_base, headers=headers("dev-acme-member"), params={"applicability": "applicable"}
    )
    assert soa_applicable.status_code == 200
    assert soa_applicable.json()["total"] == 2
    assert [item["requirement"]["requirement_code"] for item in soa_applicable.json()["items"]] == [
        "GOV-01",
        "IAM-01",
    ]

    soa_not_assessed = await rls_client.get(
        soa_base, headers=headers("dev-acme-member"), params={"applicability": "not_assessed"}
    )
    assert soa_not_assessed.status_code == 200
    assert soa_not_assessed.json()["total"] == 143
    assert soa_not_assessed.json()["items"][0]["requirement"]["requirement_code"] == "GDPR-ART25"
    soa_not_assessed_baseline = await rls_client.get(
        soa_base,
        headers=headers("dev-acme-member"),
        params={"framework_id": str(baseline_id), "applicability": "not_assessed"},
    )
    assert soa_not_assessed_baseline.status_code == 200
    assert soa_not_assessed_baseline.json()["total"] == 2
    assert [
        item["requirement"]["requirement_code"]
        for item in soa_not_assessed_baseline.json()["items"]
    ] == ["INC-01", "OPS-01"]

    soa_draft = await rls_client.get(
        soa_base, headers=headers("dev-acme-member"), params={"approval_status": "draft"}
    )
    assert soa_draft.status_code == 200
    assert soa_draft.json()["total"] == 144
    soa_draft_baseline = await rls_client.get(
        soa_base,
        headers=headers("dev-acme-member"),
        params={"framework_id": str(baseline_id), "approval_status": "draft"},
    )
    assert soa_draft_baseline.status_code == 200
    assert soa_draft_baseline.json()["total"] == 3
    assert [
        item["requirement"]["requirement_code"] for item in soa_draft_baseline.json()["items"]
    ] == ["IAM-01", "INC-01", "OPS-01"]

    soa_approved = await rls_client.get(
        soa_base, headers=headers("dev-acme-member"), params={"approval_status": "approved"}
    )
    assert soa_approved.status_code == 200
    assert soa_approved.json()["total"] == 2

    soa_combined = await rls_client.get(
        soa_base,
        headers=headers("dev-acme-member"),
        params={"approval_status": "approved", "applicability": "applicable"},
    )
    assert soa_combined.status_code == 200
    assert soa_combined.json()["total"] == 1
    assert soa_combined.json()["items"][0]["requirement"]["requirement_code"] == "GOV-01"

    soa_cloud = await rls_client.get(
        soa_base,
        headers=headers("dev-acme-member"),
        params={"framework_id": str(cloud_id)},
    )
    assert soa_cloud.status_code == 200
    assert soa_cloud.json()["total"] == 2
    assert [item["requirement"]["requirement_code"] for item in soa_cloud.json()["items"]] == [
        "CLD-01",
        "CLD-02",
    ]

    for invalid_params in (
        {"page": 0},
        {"page_size": 101},
        {"applicability": "unknown"},
        {"approval_status": "unknown"},
    ):
        invalid = await rls_client.get(
            soa_base, headers=headers("dev-acme-member"), params=invalid_params
        )
        assert invalid.status_code == 422

    globex_soa = await rls_client.get(
        f"/api/v1/organizations/{org_b}/soa",
        headers=headers("dev-globex-admin"),
        params={"q": "incident response exercises"},
    )
    assert globex_soa.status_code == 200
    assert globex_soa.json()["total"] == 1
    assert globex_soa.json()["items"][0]["requirement"]["requirement_code"] == "INC-01"
    assert [
        control["control_code"] for control in globex_soa.json()["items"][0]["mapped_controls"]
    ] == ["GLX-CTL-001"]
