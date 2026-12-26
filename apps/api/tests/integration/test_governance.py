"""PostgreSQL integration tests for AI governance and regulatory registers."""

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
async def governance_context(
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


def _ai_payload(code: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "system_code": code,
        "name": "Synthetic CV screening",
        "description": "Synthetic AI system for demo.",
        "purpose": "Synthetic applicant screening assistance.",
        "provider": "Synthetic provider",
        "lifecycle_status": "production",
        "risk_classification": "high",
        "screening_outcome": "required",
        "human_oversight": "Synthetic human review before final decisions.",
        "data_categories": "Synthetic applicant data",
        "next_review_at": "2027-06-30",
    }
    payload.update(overrides)
    return payload


def _regulatory_payload(code: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "reference_code": code,
        "title": "Synthetic regulatory update",
        "regulator": "Synthetic regulator",
        "jurisdiction": "EU",
        "summary": "Synthetic summary of a regulatory change.",
        "source_url": "https://example.test/regulatory-update",
        "published_at": "2026-12-01",
        "effective_at": "2027-08-02",
        "impact_level": "high",
        "status": "new",
    }
    payload.update(overrides)
    return payload


async def test_ai_system_register_permissions_and_tenant_scope(
    governance_context: dict[str, object],
) -> None:
    client = governance_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = governance_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    missing_org = await client.get("/api/v1/governance/ai-systems", headers=admin)
    assert missing_org.status_code == 422
    cross_tenant = await client.get(
        "/api/v1/governance/ai-systems", headers=admin, params=globex_params
    )
    assert cross_tenant.status_code == 403

    denied = await client.post(
        "/api/v1/governance/ai-systems",
        headers=member,
        params=acme_params,
        json=_ai_payload("DENY-001"),
    )
    assert denied.status_code == 403

    invalid = await client.post(
        "/api/v1/governance/ai-systems",
        headers=admin,
        params=acme_params,
        json=_ai_payload("bad code!"),
    )
    assert invalid.status_code == 422

    created = await client.post(
        "/api/v1/governance/ai-systems",
        headers=admin,
        params=acme_params,
        json=_ai_payload("ai-cv-001"),
    )
    assert created.status_code == 201, created.text
    system = created.json()
    assert system["system_code"] == "AI-CV-001"
    assert system["lifecycle_status"] == "production"
    assert system["created_by"]["email"] == "admin@synthetic-acme.test"

    duplicate = await client.post(
        "/api/v1/governance/ai-systems",
        headers=admin,
        params=acme_params,
        json=_ai_payload("AI-CV-001"),
    )
    assert duplicate.status_code == 409

    listing = await client.get(
        "/api/v1/governance/ai-systems",
        headers=member,
        params={**acme_params, "search": "CV", "risk_classification": "high"},
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == system["id"]

    updated = await client.patch(
        f"/api/v1/governance/ai-systems/{system['id']}",
        headers=admin,
        params=acme_params,
        json={"lifecycle_status": "retired", "description": "Synthetic retired system."},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["lifecycle_status"] == "retired"
    assert updated.json()["description"] == "Synthetic retired system."

    globex_system = await client.post(
        "/api/v1/governance/ai-systems",
        headers=globex_admin,
        params=globex_params,
        json=_ai_payload("AI-CV-001"),
    )
    assert globex_system.status_code == 201, globex_system.text
    acme_after = await client.get(
        "/api/v1/governance/ai-systems", headers=admin, params=acme_params
    )
    assert all(item["id"] != globex_system.json()["id"] for item in acme_after.json()["items"])

    audit = await client.get(
        f"/api/v1/organizations/{org_a}/audit-events",
        headers=admin,
        params={"limit": 100},
    )
    assert audit.status_code == 200, audit.text
    actions = {item["action"] for item in audit.json()["items"]}
    assert "governance.ai_system_created" in actions
    assert "governance.ai_system_updated" in actions


async def test_regulatory_update_register_validation_and_patch(
    governance_context: dict[str, object],
) -> None:
    client = governance_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = governance_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    acme_params = {"organization_id": str(org_a)}
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")

    frameworks = await client.get(
        f"/api/v1/organizations/{org_a}/frameworks", headers=member, params=acme_params
    )
    assert frameworks.status_code == 200, frameworks.text
    framework_id = frameworks.json()["items"][0]["id"]

    invalid = await client.post(
        "/api/v1/governance/regulatory-updates",
        headers=admin,
        params=acme_params,
        json=_regulatory_payload(
            "EU-2027-001", published_at="2027-08-02", effective_at="2027-01-01"
        ),
    )
    assert invalid.status_code == 422

    created = await client.post(
        "/api/v1/governance/regulatory-updates",
        headers=admin,
        params=acme_params,
        json=_regulatory_payload("EU-2027-001", affected_framework_id=framework_id),
    )
    assert created.status_code == 201, created.text
    update = created.json()
    assert update["reference_code"] == "EU-2027-001"
    assert update["affected_framework_id"] == framework_id
    assert update["affected_framework_code"]
    assert update["status"] == "new"

    duplicate = await client.post(
        "/api/v1/governance/regulatory-updates",
        headers=admin,
        params=acme_params,
        json=_regulatory_payload("EU-2027-001"),
    )
    assert duplicate.status_code == 409

    denied = await client.patch(
        f"/api/v1/governance/regulatory-updates/{update['id']}",
        headers=member,
        params=acme_params,
        json={"status": "assessing"},
    )
    assert denied.status_code == 403

    patched = await client.patch(
        f"/api/v1/governance/regulatory-updates/{update['id']}",
        headers=admin,
        params=acme_params,
        json={
            "status": "implemented",
            "impact_assessment": "Synthetic impact assessment completed.",
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "implemented"
    assert patched.json()["impact_assessment"] == "Synthetic impact assessment completed."

    listing = await client.get(
        "/api/v1/governance/regulatory-updates",
        headers=member,
        params={**acme_params, "status": "implemented", "impact_level": "high"},
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == update["id"]
