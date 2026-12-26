"""PostgreSQL integration tests for security gates: rate limits and malware scanning."""

import base64
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.config import AppEnvironment, AuthMode, MalwareScannerBackend, Settings
from app.core.malware import (
    MalwareDetectedError,
    MalwareScannerUnavailableError,
    MalwareScanResult,
    NoopMalwareScanner,
    ScanOutcome,
)
from app.core.storage import StorageError
from app.main import create_app
from app.modules.quarantine import service as quarantine_service

pytestmark = pytest.mark.integration

PDF_BYTES = b"%PDF-1.7\nSynthetic security gate evidence\n"


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


class _StaticScanner:
    backend = MalwareScannerBackend.NOOP

    def __init__(self, behaviour: str) -> None:
        self.behaviour = behaviour

    async def scan(self, data: bytes) -> MalwareScanResult:
        if self.behaviour == "infected":
            raise MalwareDetectedError("Synthetic-Signature")
        if self.behaviour == "unavailable":
            raise MalwareScannerUnavailableError("scanner offline")
        return MalwareScanResult(outcome=ScanOutcome.CLEAN)


@pytest.fixture
async def security_gate_context(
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


async def test_auth_endpoint_rate_limit_returns_429_with_retry_after(
    security_gate_context: dict[str, object],
) -> None:
    client = security_gate_context["client"]
    application = security_gate_context["application"]
    assert isinstance(client, httpx.AsyncClient)
    settings = application.state.settings
    settings.auth_rate_limit_max_requests = 2

    first = await client.get("/api/v1/auth/login")
    second = await client.get("/api/v1/auth/login")
    third = await client.get("/api/v1/auth/login")

    assert first.status_code == 404
    assert second.status_code == 404
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "rate_limited"
    assert int(third.headers["retry-after"]) >= 1


async def test_auth_session_and_logout_rate_limit_before_authentication(
    security_gate_context: dict[str, object],
) -> None:
    client = security_gate_context["client"]
    application = security_gate_context["application"]
    assert isinstance(client, httpx.AsyncClient)
    settings = application.state.settings
    settings.auth_rate_limit_max_requests = 2

    for method, path in (
        ("GET", "/api/v1/auth/session"),
        ("POST", "/api/v1/auth/logout"),
    ):
        responses = [
            await (client.get(path) if method == "GET" else client.post(path)) for _ in range(3)
        ]
        assert [response.status_code for response in responses] == [401, 401, 429], path
        assert responses[2].json()["error"]["code"] == "rate_limited"
        assert int(responses[2].headers["retry-after"]) >= 1


async def test_evidence_and_document_uploads_fail_closed_on_malware_or_scanner_error(
    security_gate_context: dict[str, object],
) -> None:
    client = security_gate_context["client"]
    application = security_gate_context["application"]
    storage_root = security_gate_context["storage_root"]
    phase1 = security_gate_context["phase1"]
    assert isinstance(client, httpx.AsyncClient)
    assert isinstance(storage_root, Path)
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")

    evidence = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={"title": "Synthetic malware scan evidence"},
    )
    assert evidence.status_code == 201, evidence.text
    evidence_id = evidence.json()["id"]
    document = await client.post(
        f"{base}/documents",
        headers=admin,
        json={"document_code": "SEC-MAL-001", "title": "Synthetic malware scan policy"},
    )
    assert document.status_code == 201, document.text
    document_id = document.json()["id"]

    evidence_upload = {
        "filename": "evidence.pdf",
        "content_type": "application/pdf",
        "content_base64": base64.b64encode(PDF_BYTES).decode(),
    }
    document_upload = {
        "version_label": "1.0",
        "filename": "policy.pdf",
        "content_type": "application/pdf",
        "content_base64": base64.b64encode(PDF_BYTES).decode(),
    }

    for behaviour, status, code in (
        ("infected", 422, "malware_detected"),
        ("unavailable", 503, "malware_scanner_unavailable"),
    ):
        application.state.malware_scanner = _StaticScanner(behaviour)

        evidence_response = await client.post(
            f"{base}/evidence/{evidence_id}/versions", headers=admin, json=evidence_upload
        )
        assert evidence_response.status_code == status, evidence_response.text
        assert evidence_response.json()["error"]["code"] == code
        assert "Synthetic-Signature" not in evidence_response.text

        document_response = await client.post(
            f"{base}/documents/{document_id}/versions", headers=admin, json=document_upload
        )
        assert document_response.status_code == status, document_response.text
        assert document_response.json()["error"]["code"] == code

    quarantined_files = [path for path in storage_root.rglob("*") if path.is_file()]
    assert len(quarantined_files) == 2
    assert all(
        path.relative_to(storage_root).parts[0] == "quarantine" for path in quarantined_files
    )
    evidence_after_failure = await client.get(f"{base}/evidence/{evidence_id}", headers=admin)
    assert evidence_after_failure.status_code == 200
    assert evidence_after_failure.json()["versions"] == []
    document_after_failure = await client.get(f"{base}/documents/{document_id}", headers=admin)
    assert document_after_failure.status_code == 200
    assert document_after_failure.json()["versions"] == []

    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    assert (await client.get(f"{base}/quarantine", headers=member)).status_code == 403
    audit_list = await client.get(f"{base}/quarantine", headers=auditor)
    assert audit_list.status_code == 200, audit_list.text
    items = audit_list.json()["items"]
    assert sorted(item["source_type"] for item in items) == ["document", "evidence"]
    assert all(item["status"] == "quarantined" for item in items)
    assert all(item["signature"] == "Synthetic-Signature" for item in items)
    assert "storage_key" not in audit_list.text
    quarantine_id = items[0]["id"]
    assert (
        await client.post(f"{base}/quarantine/{quarantine_id}/purge", headers=auditor)
    ).status_code == 403
    cross_tenant_purge = await client.post(
        f"{base}/quarantine/{quarantine_id}/purge", headers=headers("dev-globex-admin")
    )
    assert cross_tenant_purge.status_code == 403
    assert cross_tenant_purge.json()["error"]["code"] == "tenant_access_denied"
    purged = await client.post(f"{base}/quarantine/{quarantine_id}/purge", headers=admin)
    assert purged.status_code == 200, purged.text
    assert purged.json()["status"] == "purged"
    assert purged.json()["purged_at"] is not None
    repeat_purge = await client.post(f"{base}/quarantine/{quarantine_id}/purge", headers=admin)
    assert repeat_purge.status_code == 409
    assert len([path for path in storage_root.rglob("*") if path.is_file()]) == 1
    purged_list = await client.get(f"{base}/quarantine?status=purged", headers=admin)
    assert [item["id"] for item in purged_list.json()["items"]] == [quarantine_id]
    audit_events = await client.get(f"{base}/audit-events?limit=100", headers=admin)
    assert audit_events.status_code == 200
    actions = [event["action"] for event in audit_events.json()["items"]]
    assert actions.count("upload.quarantined") == 2
    assert actions.count("quarantine.purged") == 1

    application.state.malware_scanner = NoopMalwareScanner()
    evidence_clean = await client.post(
        f"{base}/evidence/{evidence_id}/versions", headers=admin, json=evidence_upload
    )
    assert evidence_clean.status_code == 201, evidence_clean.text
    assert evidence_clean.json()["versions"][0]["scan_status"] == "not_scanned"

    document_clean = await client.post(
        f"{base}/documents/{document_id}/versions", headers=admin, json=document_upload
    )
    assert document_clean.status_code == 201, document_clean.text
    assert document_clean.json()["versions"][0]["scan_status"] == "not_scanned"


async def test_quarantine_storage_failures_fail_closed_and_purge_is_retryable(
    security_gate_context: dict[str, object],
) -> None:
    client = security_gate_context["client"]
    application = security_gate_context["application"]
    storage_root = security_gate_context["storage_root"]
    phase1 = security_gate_context["phase1"]
    assert isinstance(client, httpx.AsyncClient)
    assert isinstance(storage_root, Path)
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    evidence = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={"title": "Synthetic quarantine storage failure evidence"},
    )
    assert evidence.status_code == 201, evidence.text
    evidence_id = evidence.json()["id"]
    upload = {
        "filename": "infected.pdf",
        "content_type": "application/pdf",
        "content_base64": base64.b64encode(PDF_BYTES).decode(),
    }
    application.state.malware_scanner = _StaticScanner("infected")
    storage = application.state.evidence_storage
    original_put = storage.put

    async def failing_put(key: str, data: bytes) -> None:
        if key.startswith("quarantine/"):
            raise StorageError("synthetic put failure")
        await original_put(key, data)

    storage.put = failing_put
    failed_upload = await client.post(
        f"{base}/evidence/{evidence_id}/versions", headers=admin, json=upload
    )
    assert failed_upload.status_code == 503
    assert failed_upload.json()["error"]["code"] == "service_unavailable"
    assert [path for path in storage_root.rglob("*") if path.is_file()] == []
    assert (await client.get(f"{base}/quarantine", headers=admin)).json()["items"] == []

    storage.put = original_put
    quarantined = await client.post(
        f"{base}/evidence/{evidence_id}/versions", headers=admin, json=upload
    )
    assert quarantined.status_code == 422, quarantined.text
    items = (await client.get(f"{base}/quarantine", headers=admin)).json()["items"]
    assert len(items) == 1
    quarantine_id = items[0]["id"]
    original_delete = storage.delete

    async def failing_delete(key: str) -> None:
        if key.startswith("quarantine/"):
            raise StorageError("synthetic delete failure")
        await original_delete(key)

    storage.delete = failing_delete
    failed_purge = await client.post(f"{base}/quarantine/{quarantine_id}/purge", headers=admin)
    assert failed_purge.status_code == 503
    assert failed_purge.json()["error"]["code"] == "service_unavailable"
    still_quarantined = (await client.get(f"{base}/quarantine", headers=admin)).json()["items"]
    assert [item["status"] for item in still_quarantined] == ["quarantined"]
    assert len([path for path in storage_root.rglob("*") if path.is_file()]) == 1

    storage.delete = original_delete
    purged = await client.post(f"{base}/quarantine/{quarantine_id}/purge", headers=admin)
    assert purged.status_code == 200, purged.text
    assert [path for path in storage_root.rglob("*") if path.is_file()] == []


async def test_quarantine_cleanup_failure_after_database_error_is_logged(
    security_gate_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = security_gate_context["client"]
    application = security_gate_context["application"]
    storage_root = security_gate_context["storage_root"]
    phase1 = security_gate_context["phase1"]
    assert isinstance(client, httpx.AsyncClient)
    assert isinstance(storage_root, Path)
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    evidence = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={"title": "Synthetic quarantine cleanup failure evidence"},
    )
    assert evidence.status_code == 201, evidence.text
    evidence_id = evidence.json()["id"]
    storage = application.state.evidence_storage
    original_delete = storage.delete

    async def failing_delete(key: str) -> None:
        if key.startswith("quarantine/"):
            raise StorageError("synthetic cleanup failure")
        await original_delete(key)

    async def failing_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("synthetic database failure")

    storage.delete = failing_delete
    monkeypatch.setattr(quarantine_service, "record_audit_event", failing_audit)
    application.state.malware_scanner = _StaticScanner("infected")
    upload = {
        "filename": "infected.pdf",
        "content_type": "application/pdf",
        "content_base64": base64.b64encode(PDF_BYTES).decode(),
    }
    with caplog.at_level(logging.WARNING, logger="app.modules.quarantine.service"):
        response = await client.post(
            f"{base}/evidence/{evidence_id}/versions", headers=admin, json=upload
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
    assert any("Quarantine blob cleanup failed" in record.getMessage() for record in caplog.records)
    assert len([path for path in storage_root.rglob("*") if path.is_file()]) == 1
    assert (await client.get(f"{base}/quarantine", headers=admin)).json()["items"] == []
    storage.delete = original_delete
