"""PostgreSQL integration tests for security gates: rate limits and malware scanning."""

import base64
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
from app.main import create_app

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

    assert [path for path in storage_root.rglob("*") if path.is_file()] == []
    evidence_after_failure = await client.get(f"{base}/evidence/{evidence_id}", headers=admin)
    assert evidence_after_failure.status_code == 200
    assert evidence_after_failure.json()["versions"] == []
    document_after_failure = await client.get(f"{base}/documents/{document_id}", headers=admin)
    assert document_after_failure.status_code == 200
    assert document_after_failure.json()["versions"] == []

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
