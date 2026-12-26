"""PostgreSQL integration tests for vendor risk and the AI drafting boundary.

Coordinator wiring notes:
- Register vendors.router and ai.router in app.api.v1.router.
- Grant vendor.read/vendor.manage/ai.use in seed.py for clean installs. The migration
  grants existing roles only, and test databases migrate before seeding.
- Add vendors, vendor_assessments and ai_drafts to the integration TRUNCATE fixture,
  migration head/table lists and db_bootstrap TABLE_GRANTS (already added there).
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.ai.dependencies import get_ai_settings
from app.modules.ai.models import AIDraft
from app.modules.ai.providers import AIResult
from app.modules.ai.settings import AISettings
from tests.test_ai_boundary_helpers import FakeProvider

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def vendor_ai_context(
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
        yield {"client": client, "phase1": phase1_data, "application": application}
    await application.state.engine.dispose()


@pytest.mark.asyncio
async def test_vendor_register_assessments_permissions_and_tenant_scope(
    vendor_ai_context: dict[str, object],
) -> None:
    client = vendor_ai_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = vendor_ai_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    memberships = phase1["memberships"]
    member_id = str(memberships[("synthetic-acme", "dev-acme-member")])
    globex_membership_id = str(memberships[("synthetic-globex", "dev-globex-admin")])
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    code = f"VND-{uuid.uuid4().hex[:8].upper()}"
    base = "/api/v1/vendors"
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}

    missing_org = await client.get(base, headers=admin)
    assert missing_org.status_code == 422
    forbidden_org = await client.get(base, headers=admin, params=globex_params)
    assert forbidden_org.status_code == 403

    created = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={
            "vendor_code": f" {code.lower()} ",
            "name": "Synthetic Cloud Hosting",
            "category": "cloud",
            "criticality": "high",
            "contact_name": "Synthetic Security Desk",
            "contact_email": "Security@Vendor.Test",
            "description": "Synthetic hosting provider for backup workloads.",
            "owner_membership_id": member_id,
            "next_review_at": "2027-06-30",
        },
    )
    assert created.status_code == 201, created.text
    vendor = created.json()
    vendor_id = vendor["id"]
    assert vendor["vendor_code"] == code
    assert vendor["criticality"] == "high"
    assert vendor["status"] == "active"
    assert vendor["category"] == "cloud"
    assert vendor["contact_email"] == "security@vendor.test"
    assert vendor["owner"]["id"] == member_id
    assert vendor["assessment_count"] == 0
    assert vendor["assessments"] == []

    duplicate = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={"vendor_code": code, "name": "Duplicate Vendor"},
    )
    assert duplicate.status_code == 409

    member_create = await client.post(
        base,
        headers=member,
        params=acme_params,
        json={"vendor_code": f"VND-{uuid.uuid4().hex[:8].upper()}", "name": "Denied"},
    )
    assert member_create.status_code == 403
    auditor_create = await client.post(
        base,
        headers=auditor,
        params=acme_params,
        json={"vendor_code": f"VND-{uuid.uuid4().hex[:8].upper()}", "name": "Denied"},
    )
    assert auditor_create.status_code == 403

    bad_code = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={"vendor_code": "x", "name": "Invalid Code"},
    )
    assert bad_code.status_code == 422
    bad_owner = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={
            "vendor_code": f"VND-{uuid.uuid4().hex[:8].upper()}",
            "name": "Foreign Owner",
            "owner_membership_id": globex_membership_id,
        },
    )
    assert bad_owner.status_code == 422

    listed_member = await client.get(base, headers=member, params={**acme_params, "search": code})
    assert listed_member.status_code == 200, listed_member.text
    listed_body = listed_member.json()
    assert listed_body["total"] == 1
    assert listed_body["limit"] == 50
    assert listed_body["offset"] == 0
    assert listed_body["items"][0]["id"] == vendor_id

    filtered = await client.get(
        base,
        headers=auditor,
        params={**acme_params, "criticality": "critical", "search": code},
    )
    assert filtered.status_code == 200
    assert filtered.json()["items"] == []

    globex_list = await client.get(
        base, headers=globex_admin, params={**globex_params, "search": code}
    )
    assert globex_list.status_code == 200
    assert globex_list.json()["items"] == []
    hidden = await client.get(f"{base}/{vendor_id}", headers=globex_admin, params=globex_params)
    assert hidden.status_code == 404

    # Same vendor code is allowed in another tenant.
    globex_created = await client.post(
        base,
        headers=globex_admin,
        params=globex_params,
        json={"vendor_code": code, "name": "Globex Synthetic Cloud Hosting"},
    )
    assert globex_created.status_code == 201, globex_created.text

    updated = await client.patch(
        f"{base}/{vendor_id}",
        headers=admin,
        params=acme_params,
        json={
            "status": "under_review",
            "criticality": "critical",
            "contact_email": "reviews@vendor.test",
            "next_review_at": "2027-08-01",
        },
    )
    assert updated.status_code == 200, updated.text
    updated_vendor = updated.json()
    assert updated_vendor["status"] == "under_review"
    assert updated_vendor["criticality"] == "critical"
    assert updated_vendor["contact_email"] == "reviews@vendor.test"
    assert updated_vendor["next_review_at"] == "2027-08-01"

    empty_update = await client.patch(
        f"{base}/{vendor_id}", headers=admin, params=acme_params, json={}
    )
    assert empty_update.status_code == 422
    member_update = await client.patch(
        f"{base}/{vendor_id}", headers=member, params=acme_params, json={"status": "inactive"}
    )
    assert member_update.status_code == 403

    bad_assessment = await client.post(
        f"{base}/{vendor_id}/assessments",
        headers=admin,
        params=acme_params,
        json={
            "assessment_date": "2027-01-15",
            "risk_rating": "high",
            "summary": "Synthetic assessment.",
            "next_review_at": "2027-01-01",
        },
    )
    assert bad_assessment.status_code == 422

    assessment = await client.post(
        f"{base}/{vendor_id}/assessments",
        headers=admin,
        params=acme_params,
        json={
            "assessment_date": "2027-01-15",
            "risk_rating": "high",
            "summary": "Synthetic annual vendor security assessment.",
            "next_review_at": "2027-07-15",
        },
    )
    assert assessment.status_code == 201, assessment.text
    assessment_body = assessment.json()
    assert assessment_body["risk_rating"] == "high"
    assert assessment_body["status"] == "completed"
    assert assessment_body["assessed_by"]["id"] == str(
        memberships[("synthetic-acme", "dev-acme-admin")]
    )

    assessments = await client.get(
        f"{base}/{vendor_id}/assessments", headers=auditor, params=acme_params
    )
    assert assessments.status_code == 200
    assert [item["id"] for item in assessments.json()["items"]] == [assessment_body["id"]]

    member_assessment = await client.post(
        f"{base}/{vendor_id}/assessments",
        headers=member,
        params=acme_params,
        json={
            "assessment_date": "2027-02-01",
            "risk_rating": "low",
            "summary": "Not allowed.",
        },
    )
    assert member_assessment.status_code == 403

    detail = await client.get(f"{base}/{vendor_id}", headers=member, params=acme_params)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["assessment_count"] == 1
    assert detail_body["assessments"][0]["id"] == assessment_body["id"]


@pytest.mark.asyncio
async def test_ai_drafts_disabled_by_default_and_fake_provider_citations(
    vendor_ai_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = vendor_ai_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    application = vendor_ai_context["application"]
    phase1 = vendor_ai_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    params = {"organization_id": str(org_a)}
    drafts_url = "/api/v1/ai/drafts"

    code = f"VND-AI-{uuid.uuid4().hex[:6].upper()}"
    vendor_response = await client.post(
        "/api/v1/vendors",
        headers=admin,
        params=params,
        json={
            "vendor_code": code,
            "name": "Synthetic AI Vendor",
            "category": "software",
            "criticality": "high",
        },
    )
    assert vendor_response.status_code == 201, vendor_response.text
    vendor_id = vendor_response.json()["id"]

    async with owner_session_factory() as session:
        before_count = await session.scalar(select(func.count()).select_from(AIDraft))

    forbidden = await client.post(
        drafts_url, headers=member, params=params, json={"prompt": "Summarize vendors"}
    )
    assert forbidden.status_code == 403

    disabled = await client.post(
        drafts_url, headers=admin, params=params, json={"prompt": "Summarize vendors"}
    )
    assert disabled.status_code == 503, disabled.text
    assert disabled.json()["error"]["code"] == "ai_disabled"

    async with owner_session_factory() as session:
        after_disabled_count = await session.scalar(select(func.count()).select_from(AIDraft))
    assert after_disabled_count == before_count

    assert application is not None
    fake = FakeProvider(
        AIResult(
            draft_text="Draft vendor summary based on the synthetic vendor register.",
            cited_source_ids=(f"vendor:{vendor_id}",),
        )
    )
    application.state.ai_provider = fake
    application.dependency_overrides[get_ai_settings] = lambda: AISettings(
        _env_file=None, enabled=True, provider="fake", model="fake-v1"
    )

    enabled = await client.post(
        drafts_url,
        headers=admin,
        params=params,
        json={"prompt": "  Summarize the vendor risk register  "},
    )
    assert enabled.status_code == 201, enabled.text
    draft = enabled.json()
    draft_id = draft["id"]
    assert draft["prompt"] == "Summarize the vendor risk register"
    assert draft["draft_text"].startswith("Draft vendor summary")
    assert draft["provider"] == "fake"
    assert draft["model"] == "fake-v1"
    assert draft["citations"] == [
        {"source_type": "vendor", "source_id": vendor_id, "title": f"{code} Synthetic AI Vendor"}
    ]

    assert len(fake.calls) == 1
    provider_prompt, provider_sources = fake.calls[0]
    assert "untrusted" in provider_prompt.lower()
    assert f"citation_id=vendor:{vendor_id}" in provider_prompt
    assert any(source.source_type == "vendor" for source in provider_sources)

    async with owner_session_factory() as session:
        stored = await session.scalar(select(AIDraft).where(AIDraft.id == uuid.UUID(draft_id)))
        assert stored is not None
        assert stored.tenant_id == org_a
        assert stored.citations == draft["citations"]
        assert stored.created_at <= datetime.now(UTC)


@pytest.mark.asyncio
async def test_ai_fake_provider_rejects_unavailable_citation(
    vendor_ai_context: dict[str, object],
) -> None:
    client = vendor_ai_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    application = vendor_ai_context["application"]
    assert application is not None
    phase1 = vendor_ai_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    admin = headers("dev-acme-admin")
    params = {"organization_id": str(org_a)}

    application.state.ai_provider = FakeProvider(
        AIResult(draft_text="Draft text.", cited_source_ids=("vendor:not-a-source",))
    )
    application.dependency_overrides[get_ai_settings] = lambda: AISettings(
        _env_file=None, enabled=True, provider="fake", model="fake-v1"
    )

    response = await client.post(
        "/api/v1/ai/drafts",
        headers=admin,
        params=params,
        json={"prompt": "Summarize vendors"},
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "ai_invalid_citations"
