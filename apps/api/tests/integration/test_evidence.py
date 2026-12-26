"""PostgreSQL integration tests for Phase 4 evidence management."""

import base64
import hashlib
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditAction, AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.isms.models import Control

pytestmark = pytest.mark.integration

PDF_BYTES = b"%PDF-1.7\nSynthetic evidence for access review\n"


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def evidence_context(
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


async def _acme_control(
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> object:
    async with owner_session_factory() as session:
        control_id = await session.scalar(
            select(Control.id).where(Control.control_code == "ACME-CTL-001")
        )
        assert control_id is not None
        return control_id


@pytest.mark.asyncio
async def test_evidence_upload_download_review_permissions_and_audit(
    evidence_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = evidence_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = evidence_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    control_id = await _acme_control(owner_session_factory)
    base = f"/api/v1/organizations/{org_id}/evidence"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")

    created = await client.post(
        base,
        headers=admin,
        json={
            "title": "Quarterly access review evidence",
            "description": "Synthetic package description.",
            "source": "Internal review",
            "collected_on": "2026-12-01",
            "review_due_on": "2027-03-01",
            "control_id": str(control_id),
        },
    )
    assert created.status_code == 201, created.text
    item = created.json()
    evidence_id = item["id"]
    assert item["status"] == "draft"
    assert item["review_state"] == "scheduled"
    assert item["versions"] == []
    assert item["owner_display_name"] == "Acme Synthetic Administrator"
    assert item["control_code"] == "ACME-CTL-001"
    assert "storage_key" not in created.text
    assert "Synthetic evidence" not in created.text

    member_create = await client.post(base, headers=member, json={"title": "Not allowed"})
    assert member_create.status_code == 403

    bad_base64 = await client.post(
        f"{base}/{evidence_id}/versions",
        headers=admin,
        json={"filename": "review.pdf", "content_type": "application/pdf", "content_base64": "%%%"},
    )
    assert bad_base64.status_code == 422

    wrong_magic = await client.post(
        f"{base}/{evidence_id}/versions",
        headers=admin,
        json={
            "filename": "review.pdf",
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(b"not a pdf").decode(),
        },
    )
    assert wrong_magic.status_code == 422

    too_large = await client.post(
        f"{base}/{evidence_id}/versions",
        headers=admin,
        json={
            "filename": "review.txt",
            "content_type": "text/plain",
            "content_base64": base64.b64encode(b"a" * 1025).decode(),
        },
    )
    assert too_large.status_code == 413

    bad_name = await client.post(
        f"{base}/{evidence_id}/versions",
        headers=admin,
        json={
            "filename": "../review.pdf",
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(PDF_BYTES).decode(),
        },
    )
    assert bad_name.status_code == 422

    uploaded = await client.post(
        f"{base}/{evidence_id}/versions",
        headers=admin,
        json={
            "filename": "review.pdf",
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(PDF_BYTES).decode(),
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    assert base64.b64encode(PDF_BYTES).decode() not in uploaded.text
    assert "storage_key" not in uploaded.text
    first = uploaded.json()
    assert first["status"] == "submitted"
    assert len(first["versions"]) == 1
    version = first["versions"][0]
    assert version["version_number"] == 1
    assert version["size_bytes"] == len(PDF_BYTES)
    assert version["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert version["scan_status"] == "not_scanned"
    assert first["control_id"] == str(control_id)

    download = await client.get(
        f"{base}/{evidence_id}/versions/{version['id']}/download", headers=auditor
    )
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    assert download.headers["content-type"] == "application/pdf"
    assert download.headers["cache-control"] == "no-store"
    assert download.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in download.headers["content-disposition"]

    forbidden_download = await client.get(
        f"{base}/{evidence_id}/versions/{version['id']}/download", headers=member
    )
    assert forbidden_download.status_code == 403

    forbidden_review = await client.post(
        f"{base}/{evidence_id}/review", headers=member, json={"decision": "reviewed"}
    )
    assert forbidden_review.status_code == 403

    reviewed = await client.post(
        f"{base}/{evidence_id}/review",
        headers=auditor,
        json={"decision": "reviewed", "note": "Synthetic review passed."},
    )
    assert reviewed.status_code == 200, reviewed.text
    after_review = reviewed.json()
    assert after_review["status"] == "reviewed"
    assert after_review["reviewer_display_name"] == "Acme Synthetic Auditor"
    assert after_review["reviewed_at"] is not None
    assert after_review["review_note"] == "Synthetic review passed."

    again = await client.post(
        f"{base}/{evidence_id}/review", headers=auditor, json={"decision": "rejected"}
    )
    assert again.status_code == 409

    second_bytes = b"%PDF-1.7\nSecond synthetic version\n"
    second = await client.post(
        f"{base}/{evidence_id}/versions",
        headers=admin,
        json={
            "filename": "review-v2.pdf",
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(second_bytes).decode(),
        },
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["status"] == "submitted"
    assert second_body["reviewed_at"] is None
    assert [v["version_number"] for v in second_body["versions"]] == [1, 2]

    listed = await client.get(base, headers=member)
    assert listed.status_code == 403
    listed = await client.get(base, headers=auditor)
    assert listed.status_code == 200
    assert [entry["id"] for entry in listed.json()["items"]] == [evidence_id]

    stored_files = list((evidence_context["storage_root"]).rglob("*"))
    stored_files = [path for path in stored_files if path.is_file()]
    assert len(stored_files) == 2
    assert all(path.name != "review.pdf" for path in stored_files)

    async with owner_session_factory() as session:
        events = list(
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == evidence_id))
        )
        actions = sorted(event.action for event in events)
        assert actions == sorted(
            [
                AuditAction.EVIDENCE_CREATED,
                AuditAction.EVIDENCE_VERSION_UPLOADED,
                AuditAction.EVIDENCE_DOWNLOADED,
                AuditAction.EVIDENCE_REVIEWED,
                AuditAction.EVIDENCE_VERSION_UPLOADED,
            ]
        )
        assert all(
            "Synthetic evidence" not in str(event.safe_metadata)
            and "content_base64" not in str(event.safe_metadata)
            for event in events
        )


@pytest.mark.asyncio
async def test_evidence_is_tenant_isolated(
    evidence_context: dict[str, object],
) -> None:
    client = evidence_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = evidence_context["phase1"]
    assert isinstance(phase1, dict)
    acme = phase1["organizations"]["synthetic-acme"]
    globex = phase1["organizations"]["synthetic-globex"]
    created = await client.post(
        f"/api/v1/organizations/{acme}/evidence",
        headers=headers("dev-acme-admin"),
        json={"title": "Acme private evidence"},
    )
    assert created.status_code == 201, created.text
    evidence_id = created.json()["id"]
    uploaded = await client.post(
        f"/api/v1/organizations/{acme}/evidence/{evidence_id}/versions",
        headers=headers("dev-acme-admin"),
        json={
            "filename": "review.pdf",
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(PDF_BYTES).decode(),
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    version_id = uploaded.json()["versions"][0]["id"]

    list_globex = await client.get(
        f"/api/v1/organizations/{globex}/evidence", headers=headers("dev-globex-admin")
    )
    assert list_globex.status_code == 200
    assert list_globex.json()["items"] == []

    direct = await client.get(
        f"/api/v1/organizations/{globex}/evidence/{evidence_id}",
        headers=headers("dev-globex-admin"),
    )
    assert direct.status_code == 404
    download = await client.get(
        f"/api/v1/organizations/{globex}/evidence/{evidence_id}/versions/{version_id}/download",
        headers=headers("dev-globex-admin"),
    )
    assert download.status_code == 404
    cross_review = await client.post(
        f"/api/v1/organizations/{globex}/evidence/{evidence_id}/review",
        headers=headers("dev-globex-admin"),
        json={"decision": "reviewed"},
    )
    assert cross_review.status_code == 404
    cross_org_path = await client.get(
        f"/api/v1/organizations/{globex}/evidence/{evidence_id}",
        headers=headers("dev-acme-admin"),
    )
    assert cross_org_path.status_code == 403
