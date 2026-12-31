"""Vendor risk questionnaire lifecycle, scoring and tenant isolation tests."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.vendors.questionnaire import (
    QUESTIONNAIRE_QUESTIONS,
    add_one_year,
    risk_rating_for_score,
)

pytestmark = pytest.mark.integration

QUESTION_CODES = [question.code for question in QUESTIONNAIRE_QUESTIONS]


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def questionnaire_context(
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


async def _create_vendor(
    client: httpx.AsyncClient, admin: dict[str, str], params: dict[str, str]
) -> str:
    response = await client.post(
        "/api/v1/vendors",
        headers=admin,
        params=params,
        json={
            "vendor_code": f"VND-Q-{uuid.uuid4().hex[:6].upper()}",
            "name": "Synthetic Questionnaire Vendor",
            "category": "cloud",
            "criticality": "high",
        },
    )
    assert response.status_code == 201, response.text
    vendor_id: str = response.json()["id"]
    return vendor_id


def _answers(option: str) -> list[dict[str, str]]:
    return [{"question_code": code, "answer": option} for code in QUESTION_CODES]


@pytest.mark.asyncio
async def test_vendor_questionnaire_lifecycle_and_tenant_scope(
    questionnaire_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = questionnaire_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = questionnaire_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    memberships = phase1["memberships"]
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    acme_params = {"organization_id": str(org_a)}
    globex_params = {"organization_id": str(org_b)}

    vendor_id = await _create_vendor(client, admin, acme_params)
    base = f"/api/v1/vendors/{vendor_id}/questionnaires"

    empty = await client.get(base, headers=member, params=acme_params)
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"items": []}

    denied_create = await client.post(
        base, headers=member, params=acme_params, json={"title": "Denied"}
    )
    assert denied_create.status_code == 403
    denied_auditor = await client.post(
        base, headers=auditor, params=acme_params, json={"title": "Denied"}
    )
    assert denied_auditor.status_code == 403
    blank_title = await client.post(
        base, headers=admin, params=acme_params, json={"title": "   "}
    )
    assert blank_title.status_code == 422
    forbidden_org = await client.get(base, headers=admin, params=globex_params)
    assert forbidden_org.status_code == 403

    created = await client.post(
        base,
        headers=admin,
        params=acme_params,
        json={"title": "  Annual security review  ", "due_date": "2027-03-31"},
    )
    assert created.status_code == 201, created.text
    questionnaire = created.json()
    questionnaire_id = questionnaire["id"]
    assert questionnaire["title"] == "Annual security review"
    assert questionnaire["status"] == "draft"
    assert questionnaire["due_date"] == "2027-03-31"
    assert questionnaire["sent_at"] is None
    assert questionnaire["completed_at"] is None
    assert questionnaire["score"] is None
    assert questionnaire["risk_rating"] is None
    assert questionnaire["created_by"]["id"] == str(
        memberships[("synthetic-acme", "dev-acme-admin")]
    )
    assert [item["code"] for item in questionnaire["questions"]] == QUESTION_CODES
    assert all(
        item["answer"] is None and item["score"] is None for item in questionnaire["questions"]
    )

    hidden = await client.get(
        f"{base}/{questionnaire_id}", headers=globex_admin, params=globex_params
    )
    assert hidden.status_code == 404
    missing = await client.get(
        f"{base}/{uuid.uuid4()}", headers=admin, params=acme_params
    )
    assert missing.status_code == 404

    draft_submit = await client.post(
        f"{base}/{questionnaire_id}/submit",
        headers=admin,
        params=acme_params,
        json={"answers": _answers("yes")},
    )
    assert draft_submit.status_code == 409

    denied_send = await client.post(
        f"{base}/{questionnaire_id}/send", headers=member, params=acme_params
    )
    assert denied_send.status_code == 403
    sent = await client.post(f"{base}/{questionnaire_id}/send", headers=admin, params=acme_params)
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "sent"
    assert sent.json()["sent_at"] is not None
    resent = await client.post(f"{base}/{questionnaire_id}/send", headers=admin, params=acme_params)
    assert resent.status_code == 409

    incomplete = await client.post(
        f"{base}/{questionnaire_id}/submit",
        headers=admin,
        params=acme_params,
        json={"answers": [{"question_code": QUESTION_CODES[0], "answer": "yes"}]},
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["error"]["code"] == "validation_error"
    unknown = await client.post(
        f"{base}/{questionnaire_id}/submit",
        headers=admin,
        params=acme_params,
        json={"answers": [*_answers("yes"), {"question_code": "NOPE", "answer": "yes"}]},
    )
    assert unknown.status_code == 422
    duplicate = await client.post(
        f"{base}/{questionnaire_id}/submit",
        headers=admin,
        params=acme_params,
        json={"answers": [*_answers("yes"), {"question_code": QUESTION_CODES[0], "answer": "no"}]},
    )
    assert duplicate.status_code == 422

    denied_submit = await client.post(
        f"{base}/{questionnaire_id}/submit",
        headers=member,
        params=acme_params,
        json={"answers": _answers("yes")},
    )
    assert denied_submit.status_code == 403

    answers = _answers("yes")
    for item in answers:
        if item["question_code"] == "VULNERABILITY":
            item["answer"] = "partial"
        if item["question_code"] == "OFFBOARDING":
            item["answer"] = "not_applicable"
    submitted = await client.post(
        f"{base}/{questionnaire_id}/submit",
        headers=admin,
        params=acme_params,
        json={"answers": answers},
    )
    assert submitted.status_code == 200, submitted.text
    completed = submitted.json()
    assert completed["status"] == "completed"
    assert completed["score"] == 94
    assert completed["risk_rating"] == "low"
    assert completed["completed_at"] is not None
    answers_by_code = {item["code"]: item for item in completed["questions"]}
    assert answers_by_code["VULNERABILITY"]["answer"] == "partial"
    assert answers_by_code["VULNERABILITY"]["score"] == 1
    assert answers_by_code["OFFBOARDING"]["answer"] == "not_applicable"
    assert answers_by_code["OFFBOARDING"]["score"] is None
    assert answers_by_code["MFA"]["score"] == 2

    completed_at = datetime.fromisoformat(completed["completed_at"])
    expected_review = add_one_year(completed_at.astimezone(UTC).date()).isoformat()

    again = await client.post(
        f"{base}/{questionnaire_id}/submit",
        headers=admin,
        params=acme_params,
        json={"answers": answers},
    )
    assert again.status_code == 409

    vendor_detail = await client.get(
        f"/api/v1/vendors/{vendor_id}", headers=member, params=acme_params
    )
    assert vendor_detail.status_code == 200, vendor_detail.text
    vendor_body = vendor_detail.json()
    assert vendor_body["next_review_at"] == expected_review
    assert vendor_body["assessment_count"] == 1
    assessment = vendor_body["assessments"][0]
    assert assessment["risk_rating"] == "low"
    assert assessment["status"] == "completed"
    assert assessment["next_review_at"] == expected_review
    assert "Annual security review" in assessment["summary"]
    assert "94/100" in assessment["summary"]
    assert assessment["assessed_by"]["id"] == str(memberships[("synthetic-acme", "dev-acme-admin")])

    listed = await client.get(base, headers=auditor, params=acme_params)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [questionnaire_id]
    detail = await client.get(f"{base}/{questionnaire_id}", headers=member, params=acme_params)
    assert detail.status_code == 200
    assert detail.json()["status"] == "completed"

    async with owner_session_factory() as session:
        actions = list(
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.entity_id == uuid.UUID(questionnaire_id))
            )
        )
    assert {
        "vendor.questionnaire_created",
        "vendor.questionnaire_sent",
        "vendor.questionnaire_completed",
    } <= set(actions)


@pytest.mark.asyncio
async def test_vendor_questionnaire_rating_bands(
    questionnaire_context: dict[str, object],
) -> None:
    client = questionnaire_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = questionnaire_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    admin = headers("dev-acme-admin")
    params = {"organization_id": str(org_a)}
    vendor_id = await _create_vendor(client, admin, params)
    base = f"/api/v1/vendors/{vendor_id}/questionnaires"

    async def run(title: str, option: str) -> dict[str, Any]:
        created = await client.post(base, headers=admin, params=params, json={"title": title})
        assert created.status_code == 201, created.text
        questionnaire_id = created.json()["id"]
        sent = await client.post(
            f"{base}/{questionnaire_id}/send", headers=admin, params=params
        )
        assert sent.status_code == 200, sent.text
        submitted = await client.post(
            f"{base}/{questionnaire_id}/submit",
            headers=admin,
            params=params,
            json={"answers": _answers(option)},
        )
        assert submitted.status_code == 200, submitted.text
        return submitted.json()

    none_met = await run("No controls met", "no")
    assert none_met["score"] == 0
    assert none_met["risk_rating"] == "critical"
    all_na = await run("All not applicable", "not_applicable")
    assert all_na["score"] == 100
    assert all_na["risk_rating"] == "low"
    partial_only = await run("Partial controls", "partial")
    assert partial_only["score"] == 50
    assert partial_only["risk_rating"] == "high"

    assert risk_rating_for_score(85) == "low"
    assert risk_rating_for_score(84) == "medium"
    assert risk_rating_for_score(65) == "medium"
    assert risk_rating_for_score(64) == "high"
    assert risk_rating_for_score(45) == "high"
    assert risk_rating_for_score(44) == "critical"
