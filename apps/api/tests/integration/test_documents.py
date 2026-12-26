"""PostgreSQL integration tests for the Phase 4 controlled document register."""

import base64
import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditAction, AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app

pytestmark = pytest.mark.integration

PDF_BYTES = b"%PDF-1.7\nSynthetic controlled policy document\n"


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def document_context(
    app_database_url: str, phase1_data: dict[str, object], tmp_path: Path
) -> AsyncIterator[dict[str, object]]:
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DEV,
        database_url=app_database_url,
        evidence_storage_path=str(tmp_path / "evidence"),
        evidence_max_upload_bytes=1024,
        log_level="WARNING",
        api_docs_enabled=False,
    )
    application = create_app(settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "client": client,
            "application": application,
            "storage_root": tmp_path / "evidence",
            "phase1": phase1_data,
        }
    await application.state.engine.dispose()


def upload_body(
    *,
    version_label: str = "1.0",
    filename: str = "policy.pdf",
    content_type: str = "application/pdf",
    data: bytes = PDF_BYTES,
    change_summary: str | None = "Initial issue",
) -> dict[str, object]:
    return {
        "version_label": version_label,
        "filename": filename,
        "content_type": content_type,
        "content_base64": base64.b64encode(data).decode(),
        "change_summary": change_summary,
    }


@pytest.mark.asyncio
async def test_document_versions_approval_permissions_and_audit(
    document_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = document_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = document_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    base = f"/api/v1/organizations/{org_id}/documents"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")

    created = await client.post(
        base,
        headers=admin,
        json={
            "document_code": "acme-pol-001",
            "title": "Access control policy",
            "description": "Synthetic controlled policy.",
            "document_type": "policy",
            "review_due_on": "2027-06-30",
        },
    )
    assert created.status_code == 201, created.text
    document = created.json()
    document_id = document["id"]
    assert document["document_code"] == "ACME-POL-001"
    assert document["status"] == "draft"
    assert document["versions"] == []
    assert document["owner_display_name"] == "Acme Synthetic Administrator"
    assert document["review_state"] == "scheduled"
    assert "storage_key" not in created.text

    duplicate = await client.post(
        base,
        headers=admin,
        json={"document_code": "ACME-POL-001", "title": "Duplicate"},
    )
    assert duplicate.status_code == 409

    member_create = await client.post(
        base, headers=member, json={"document_code": "ACME-POL-002", "title": "Not allowed"}
    )
    assert member_create.status_code == 403
    auditor_create = await client.post(
        base, headers=auditor, json={"document_code": "ACME-POL-003", "title": "Not allowed"}
    )
    assert auditor_create.status_code == 403

    bad_base64 = await client.post(
        f"{base}/{document_id}/versions",
        headers=admin,
        json={
            "version_label": "1.0",
            "filename": "policy.pdf",
            "content_type": "application/pdf",
            "content_base64": "%%%",
        },
    )
    assert bad_base64.status_code == 422
    wrong_magic = await client.post(
        f"{base}/{document_id}/versions",
        headers=admin,
        json=upload_body(data=b"not a pdf"),
    )
    assert wrong_magic.status_code == 422
    too_large = await client.post(
        f"{base}/{document_id}/versions",
        headers=admin,
        json=upload_body(filename="policy.txt", content_type="text/plain", data=b"a" * 1025),
    )
    assert too_large.status_code == 413
    bad_name = await client.post(
        f"{base}/{document_id}/versions",
        headers=admin,
        json=upload_body(filename="../policy.pdf"),
    )
    assert bad_name.status_code == 422
    bad_label = await client.post(
        f"{base}/{document_id}/versions",
        headers=admin,
        json=upload_body(version_label="../1.0"),
    )
    assert bad_label.status_code == 422

    uploaded = await client.post(
        f"{base}/{document_id}/versions", headers=admin, json=upload_body()
    )
    assert uploaded.status_code == 201, uploaded.text
    assert base64.b64encode(PDF_BYTES).decode() not in uploaded.text
    assert "storage_key" not in uploaded.text
    after_upload = uploaded.json()
    assert after_upload["status"] == "in_review"
    assert len(after_upload["versions"]) == 1
    version = after_upload["versions"][0]
    assert version["version_label"] == "1.0"
    assert version["size_bytes"] == len(PDF_BYTES)
    assert version["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert version["scan_status"] == "not_scanned"
    assert version["approval_status"] == "pending"
    assert version["uploaded_by_display_name"] == "Acme Synthetic Administrator"
    assert version["change_summary"] == "Initial issue"

    duplicate_label = await client.post(
        f"{base}/{document_id}/versions", headers=admin, json=upload_body()
    )
    assert duplicate_label.status_code == 409

    download = await client.get(
        f"{base}/{document_id}/versions/{version['id']}/download", headers=member
    )
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    assert download.headers["content-type"] == "application/pdf"
    assert download.headers["cache-control"] == "no-store"
    assert download.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in download.headers["content-disposition"]

    forbidden_decision = await client.post(
        f"{base}/{document_id}/versions/{version['id']}/decision",
        headers=member,
        json={"decision": "approved"},
    )
    assert forbidden_decision.status_code == 403

    approved = await client.post(
        f"{base}/{document_id}/versions/{version['id']}/decision",
        headers=auditor,
        json={"decision": "approved", "note": "Synthetic approval."},
    )
    assert approved.status_code == 200, approved.text
    after_approval = approved.json()
    assert after_approval["status"] == "approved"
    assert after_approval["versions"][0]["approval_status"] == "approved"
    assert after_approval["versions"][0]["approver_display_name"] == "Acme Synthetic Auditor"
    assert after_approval["versions"][0]["approved_at"] is not None
    assert after_approval["versions"][0]["approval_note"] == "Synthetic approval."

    decision_again = await client.post(
        f"{base}/{document_id}/versions/{version['id']}/decision",
        headers=auditor,
        json={"decision": "rejected", "note": "Should conflict."},
    )
    assert decision_again.status_code == 409

    second_bytes = b"%PDF-1.7\nSecond synthetic document version\n"
    second = await client.post(
        f"{base}/{document_id}/versions",
        headers=admin,
        json=upload_body(version_label="1.1", filename="policy-v1.1.pdf", data=second_bytes),
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["status"] == "in_review"
    assert [v["version_label"] for v in second_body["versions"]] == ["1.0", "1.1"]
    assert [v["approval_status"] for v in second_body["versions"]] == ["approved", "pending"]
    second_version_id = second_body["versions"][1]["id"]

    reject_without_note = await client.post(
        f"{base}/{document_id}/versions/{second_version_id}/decision",
        headers=auditor,
        json={"decision": "rejected"},
    )
    assert reject_without_note.status_code == 422

    stale_decision = await client.post(
        f"{base}/{document_id}/versions/{version['id']}/decision",
        headers=auditor,
        json={"decision": "approved"},
    )
    assert stale_decision.status_code == 409

    rejected = await client.post(
        f"{base}/{document_id}/versions/{second_version_id}/decision",
        headers=auditor,
        json={"decision": "rejected", "note": "Synthetic rejection."},
    )
    assert rejected.status_code == 200, rejected.text
    rejected_body = rejected.json()
    assert rejected_body["status"] == "rejected"
    assert rejected_body["versions"][1]["approval_status"] == "rejected"
    assert rejected_body["versions"][1]["approval_note"] == "Synthetic rejection."

    third = await client.post(
        f"{base}/{document_id}/versions",
        headers=admin,
        json=upload_body(version_label="1.2", data=b"%PDF-1.7\nThird synthetic version\n"),
    )
    assert third.status_code == 201, third.text
    third_body = third.json()
    assert third_body["status"] == "in_review"
    assert [v["version_label"] for v in third_body["versions"]] == ["1.0", "1.1", "1.2"]
    third_version_id = third_body["versions"][2]["id"]
    final = await client.post(
        f"{base}/{document_id}/versions/{third_version_id}/decision",
        headers=admin,
        json={"decision": "approved"},
    )
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "approved"

    stored_files = list((document_context["storage_root"]).rglob("*"))
    stored_files = [path for path in stored_files if path.is_file()]
    assert len(stored_files) == 3
    assert all(path.name != "policy.pdf" for path in stored_files)

    async with owner_session_factory() as session:
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == document_id))
        )
        actions = sorted(event.action for event in events)
        assert actions == sorted(
            [
                AuditAction.DOCUMENT_CREATED,
                AuditAction.DOCUMENT_VERSION_UPLOADED,
                AuditAction.DOCUMENT_DOWNLOADED,
                AuditAction.DOCUMENT_VERSION_APPROVED,
                AuditAction.DOCUMENT_VERSION_UPLOADED,
                AuditAction.DOCUMENT_VERSION_REJECTED,
                AuditAction.DOCUMENT_VERSION_UPLOADED,
                AuditAction.DOCUMENT_VERSION_APPROVED,
            ]
        )
        assert all(
            "Synthetic controlled" not in str(event.safe_metadata)
            and "content_base64" not in str(event.safe_metadata)
            and "storage_key" not in str(event.safe_metadata)
            and "policy.pdf" not in str(event.safe_metadata)
            for event in events
        )


@pytest.mark.asyncio
async def test_document_review_indicators_and_tenant_isolation(
    document_context: dict[str, object],
) -> None:
    client = document_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = document_context["phase1"]
    assert isinstance(phase1, dict)
    acme = phase1["organizations"]["synthetic-acme"]
    globex = phase1["organizations"]["synthetic-globex"]
    admin = headers("dev-acme-admin")
    today = datetime.now(UTC).date()
    base = f"/api/v1/organizations/{acme}/documents"

    expected_states = {
        "ACME-OVERDUE": ("overdue", today - timedelta(days=1)),
        "ACME-DUESOON": ("due_soon", today + timedelta(days=10)),
        "ACME-LATER": ("scheduled", today + timedelta(days=60)),
        "ACME-NODATE": ("not_set", None),
    }
    created_ids: dict[str, str] = {}
    for code, (_, due) in expected_states.items():
        response = await client.post(
            base,
            headers=admin,
            json={
                "document_code": code,
                "title": f"Synthetic {code}",
                "document_type": "procedure",
                "review_due_on": due.isoformat() if isinstance(due, date) else None,
            },
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["review_state"] == expected_states[code][0]
        created_ids[code] = body["id"]

    document_id = created_ids["ACME-OVERDUE"]
    uploaded = await client.post(
        f"{base}/{document_id}/versions", headers=admin, json=upload_body()
    )
    assert uploaded.status_code == 201, uploaded.text
    version_id = uploaded.json()["versions"][0]["id"]

    list_globex = await client.get(
        f"/api/v1/organizations/{globex}/documents", headers=headers("dev-globex-admin")
    )
    assert list_globex.status_code == 200
    assert list_globex.json()["items"] == []

    direct = await client.get(
        f"/api/v1/organizations/{globex}/documents/{document_id}",
        headers=headers("dev-globex-admin"),
    )
    assert direct.status_code == 404
    download = await client.get(
        f"/api/v1/organizations/{globex}/documents/{document_id}/versions/{version_id}/download",
        headers=headers("dev-globex-admin"),
    )
    assert download.status_code == 404
    cross_decision = await client.post(
        f"/api/v1/organizations/{globex}/documents/{document_id}/versions/{version_id}/decision",
        headers=headers("dev-globex-admin"),
        json={"decision": "approved"},
    )
    assert cross_decision.status_code == 404
    cross_org_path = await client.get(
        f"/api/v1/organizations/{globex}/documents/{document_id}", headers=admin
    )
    assert cross_org_path.status_code == 403
