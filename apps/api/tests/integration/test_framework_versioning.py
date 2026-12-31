"""PostgreSQL integration tests for framework versioning and cross-framework mappings."""

from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def fv_context(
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
        yield {"client": client, "phase1": phase1_data, "owner_sessions": owner_sessions}
    await owner_engine.dispose()
    await application.state.engine.dispose()


async def _framework_and_requirements(
    client: httpx.AsyncClient, params: dict[str, str], headers_auth: dict[str, str]
) -> tuple[str, str, str]:
    base = f"/api/v1/organizations/{params['organization_id']}"
    frameworks = await client.get(f"{base}/frameworks", headers=headers_auth)
    assert frameworks.status_code == 200, frameworks.text
    framework_id = next(
        item["id"] for item in frameworks.json()["items"] if item["code"] == "synthetic-baseline"
    )
    requirements = await client.get(
        f"{base}/requirements",
        headers=headers_auth,
        params={"framework_id": framework_id, "page_size": 100},
    )
    assert requirements.status_code == 200, requirements.text
    by_code = {item["requirement_code"]: item["id"] for item in requirements.json()["items"]}
    return framework_id, by_code["GOV-01"], by_code["IAM-01"]


async def test_framework_versions_and_cross_mapping_approval(
    fv_context: dict[str, object],
) -> None:
    client = fv_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = fv_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    acme_base = f"/api/v1/organizations/{org_a}"
    globex_base = f"/api/v1/organizations/{org_b}"

    framework_id, source_id, target_id = await _framework_and_requirements(
        client, acme_params, admin
    )
    missing_org = await client.get(
        "/api/v1/organizations/not-a-uuid/framework-versions", headers=admin
    )
    assert missing_org.status_code == 422
    cross_tenant = await client.get(f"{globex_base}/framework-versions", headers=admin)
    assert cross_tenant.status_code == 403

    denied = await client.post(
        f"{acme_base}/framework-versions",
        headers=member,
        params=acme_params,
        json={"framework_id": framework_id, "version_label": "2027.1"},
    )
    assert denied.status_code == 403

    invalid = await client.post(
        f"{acme_base}/framework-versions",
        headers=admin,
        params=acme_params,
        json={
            "framework_id": framework_id,
            "version_label": "2027.1",
            "effective_from": "2027-12-31",
            "effective_to": "2027-01-01",
        },
    )
    assert invalid.status_code == 422

    created = await client.post(
        f"{acme_base}/framework-versions",
        headers=admin,
        params=acme_params,
        json={
            "framework_id": framework_id,
            "version_label": "2027.1",
            "status": "draft",
            "effective_from": "2027-01-01",
            "source_reference": "Synthetic change note",
            "change_summary": "Synthetic annual revision.",
        },
    )
    assert created.status_code == 201, created.text
    version = created.json()
    assert version["status"] == "draft"
    assert version["framework_code"]
    assert version["created_by"]["email"] == "admin@synthetic-acme.test"

    duplicate = await client.post(
        f"{acme_base}/framework-versions",
        headers=admin,
        params=acme_params,
        json={"framework_id": framework_id, "version_label": "2027.1"},
    )
    assert duplicate.status_code == 409

    updated = await client.patch(
        f"{acme_base}/framework-versions/{version['id']}",
        headers=admin,
        params=acme_params,
        json={"status": "active", "change_summary": "Synthetic activated revision."},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "active"

    listing = await client.get(
        f"{acme_base}/framework-versions", headers=member, params=acme_params
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == version["id"]

    globex_version = await client.post(
        f"{globex_base}/framework-versions",
        headers=globex_admin,
        params=globex_params,
        json={"framework_id": framework_id, "version_label": "2027.1"},
    )
    assert globex_version.status_code == 201, globex_version.text
    assert globex_version.json()["id"] != version["id"]

    mapping_denied = await client.post(
        f"{acme_base}/cross-framework-mappings",
        headers=member,
        params=acme_params,
        json={
            "source_requirement_id": source_id,
            "target_requirement_id": target_id,
            "relationship": "equivalent",
            "rationale": "Synthetic mapping rationale.",
        },
    )
    assert mapping_denied.status_code == 403

    self_map = await client.post(
        f"{acme_base}/cross-framework-mappings",
        headers=admin,
        params=acme_params,
        json={
            "source_requirement_id": source_id,
            "target_requirement_id": source_id,
            "relationship": "related",
            "rationale": "Synthetic mapping rationale.",
        },
    )
    assert self_map.status_code == 422

    mapping = await client.post(
        f"{acme_base}/cross-framework-mappings",
        headers=admin,
        params=acme_params,
        json={
            "source_requirement_id": source_id,
            "target_requirement_id": target_id,
            "relationship": "equivalent",
            "rationale": "Synthetic mapping rationale.",
        },
    )
    assert mapping.status_code == 201, mapping.text
    mapping_body = mapping.json()
    assert mapping_body["status"] == "pending"
    assert mapping_body["reviewed_by"] is None

    duplicate_mapping = await client.post(
        f"{acme_base}/cross-framework-mappings",
        headers=admin,
        params=acme_params,
        json={
            "source_requirement_id": source_id,
            "target_requirement_id": target_id,
            "relationship": "partial",
            "rationale": "Synthetic duplicate rationale.",
        },
    )
    assert duplicate_mapping.status_code == 409

    review_denied = await client.patch(
        f"{acme_base}/cross-framework-mappings/{mapping_body['id']}/review",
        headers=member,
        params=acme_params,
        json={"status": "approved"},
    )
    assert review_denied.status_code == 403

    reject_without_note = await client.patch(
        f"{acme_base}/cross-framework-mappings/{mapping_body['id']}/review",
        headers=admin,
        params=acme_params,
        json={"status": "rejected"},
    )
    assert reject_without_note.status_code == 422

    reviewed = await client.patch(
        f"{acme_base}/cross-framework-mappings/{mapping_body['id']}/review",
        headers=admin,
        params=acme_params,
        json={"status": "approved", "review_note": "Synthetic approval."},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "approved"
    assert reviewed.json()["reviewed_by"]["email"] == "admin@synthetic-acme.test"

    second_review = await client.patch(
        f"{acme_base}/cross-framework-mappings/{mapping_body['id']}/review",
        headers=admin,
        params=acme_params,
        json={"status": "rejected", "review_note": "Synthetic reversal."},
    )
    assert second_review.status_code == 409

    mappings = await client.get(
        f"{acme_base}/cross-framework-mappings",
        headers=member,
        params={
            **acme_params,
            "status": "approved",
            "source_requirement_id": source_id,
        },
    )
    assert mappings.status_code == 200, mappings.text
    assert mappings.json()["total"] == 1
    assert mappings.json()["items"][0]["id"] == mapping_body["id"]

    globex_mapping = await client.post(
        f"{globex_base}/cross-framework-mappings",
        headers=globex_admin,
        params=globex_params,
        json={
            "source_requirement_id": source_id,
            "target_requirement_id": target_id,
            "relationship": "related",
            "rationale": "Synthetic other tenant rationale.",
        },
    )
    assert globex_mapping.status_code == 201, globex_mapping.text
    acme_after_globex = await client.get(
        f"{acme_base}/cross-framework-mappings", headers=admin, params=acme_params
    )
    assert all(
        item["id"] != globex_mapping.json()["id"] for item in acme_after_globex.json()["items"]
    )
