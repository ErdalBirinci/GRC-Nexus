"""PostgreSQL integration tests for the audit package ZIP export."""

import io
import json
import uuid
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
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

EXPECTED_FILES = {
    "audit-summary.pdf",
    "findings.csv",
    "actions.csv",
    "evidence.csv",
    "manifest.json",
}


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def package_context(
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


async def _control_id(session_factory: async_sessionmaker[AsyncSession], code: str) -> str:
    async with session_factory() as session:
        control_id = await session.scalar(select(Control.id).where(Control.control_code == code))
        assert control_id is not None
        return str(control_id)


async def _create_audit(
    client: httpx.AsyncClient,
    base: str,
    admin: dict[str, str],
    auditor: dict[str, str],
    auditor_membership_id: str,
    audit_code: str,
) -> str:
    created = await client.post(
        f"{base}/audits",
        headers=auditor,
        json={
            "audit_code": audit_code,
            "title": "Synthetic audit package scope",
            "audit_type": "internal",
            "scope": "Synthetic backup monitoring control.",
            "criteria": "Synthetic internal baseline 2026.1.",
            "lead_auditor_membership_id": auditor_membership_id,
            "planned_start": "2027-04-01",
            "planned_end": "2027-04-15",
        },
    )
    assert created.status_code == 201, created.text
    audit_id = created.json()["id"]
    approved = await client.post(
        f"{base}/audits/{audit_id}/approval",
        headers=admin,
        json={"decision": "approved"},
    )
    assert approved.status_code == 200, approved.text
    started = await client.patch(
        f"{base}/audits/{audit_id}", headers=auditor, json={"status": "in_progress"}
    )
    assert started.status_code == 200, started.text
    return str(audit_id)


@pytest.mark.asyncio
async def test_audit_package_contains_pdf_csv_manifest_and_records_export(
    package_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = package_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = package_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    memberships = phase1["memberships"]
    member_id = str(memberships[("synthetic-acme", "dev-acme-member")])
    auditor_id = str(memberships[("synthetic-acme", "dev-acme-auditor")])
    control_id = await _control_id(owner_session_factory, "ACME-CTL-001")
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")

    audit_id = await _create_audit(client, base, admin, auditor, auditor_id, "AUD-PKG-01")
    linked = await client.put(
        f"{base}/audits/{audit_id}/controls/{control_id}", headers=auditor, json={}
    )
    assert linked.status_code == 200, linked.text

    evidence = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={
            "title": "Synthetic access review package evidence",
            "owner_membership_id": auditor_id,
            "control_id": control_id,
        },
    )
    assert evidence.status_code == 201, evidence.text
    evidence_id = evidence.json()["id"]

    test = await client.post(
        f"{base}/audits/{audit_id}/tests",
        headers=auditor,
        json={
            "control_id": control_id,
            "test_objective": "Confirm quarterly access reviews complete",
            "test_procedure": "Inspect the synthetic access review record.",
            "result": "fail",
            "notes": "Synthetic access review package sample.",
            "evidence_id": evidence_id,
        },
    )
    assert test.status_code == 201, test.text

    finding = await client.post(
        f"{base}/audits/{audit_id}/findings",
        headers=auditor,
        json={
            "finding_code": "FND-PKG-01",
            "control_id": control_id,
            "title": "Access review evidence incomplete",
            "description": "Synthetic finding: the access review sample is incomplete.",
            "severity": "high",
            "root_cause": "Synthetic review checklist omitted one user group.",
            "owner_membership_id": member_id,
            "due_date": (datetime.now(UTC).date() + timedelta(days=20)).isoformat(),
        },
    )
    assert finding.status_code == 201, finding.text
    finding_id = finding.json()["id"]

    action = await client.post(
        f"{base}/findings/{finding_id}/actions",
        headers=admin,
        json={
            "title": "Update synthetic access review checklist",
            "description": "Add the missing user group to the synthetic review checklist.",
            "owner_membership_id": member_id,
            "priority": "high",
            "due_date": (datetime.now(UTC).date() + timedelta(days=10)).isoformat(),
        },
    )
    assert action.status_code == 201, action.text
    action_id = action.json()["id"]
    action_code = action.json()["action_code"]

    action_link = await client.post(
        f"{base}/actions/{action_id}/evidence",
        headers=admin,
        json={"evidence_id": evidence_id},
    )
    assert action_link.status_code == 201, action_link.text

    # A member without audit program access cannot export the package.
    forbidden = await client.get(f"{base}/audits/{audit_id}/package.zip", headers=member)
    assert forbidden.status_code == 403

    # Another tenant cannot reach the audit package.
    other_org_id = phase1["organizations"]["synthetic-globex"]
    not_found = await client.get(
        f"/api/v1/organizations/{other_org_id}/audits/{audit_id}/package.zip",
        headers=headers("dev-globex-admin"),
    )
    assert not_found.status_code == 404

    response = await client.get(f"{base}/audits/{audit_id}/package.zip", headers=auditor)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="grc-nexus-audit-AUD-PKG-01-package-synthetic-demo.zip"'
    )
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-data-classification"] == "synthetic-demo"

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == EXPECTED_FILES
        pdf = archive.read("audit-summary.pdf")
        findings_csv = archive.read("findings.csv").decode("utf-8")
        actions_csv = archive.read("actions.csv").decode("utf-8")
        evidence_csv = archive.read("evidence.csv").decode("utf-8")
        manifest = json.loads(archive.read("manifest.json"))

    assert pdf.startswith(b"%PDF-1.4")
    assert b"GRC Nexus Audit Package" in pdf
    assert b"AUD-PKG-01" in pdf

    assert "Finding code,Title,Severity,Status" in findings_csv.splitlines()[0]
    assert "FND-PKG-01" in findings_csv
    assert "Access review evidence incomplete" in findings_csv
    assert b"Linked evidence" in pdf
    assert b"FND-PKG-01" in pdf

    assert "Action code,Title,Finding code,Status" in actions_csv.splitlines()[0]
    assert action_code in actions_csv
    assert "FND-PKG-01" in actions_csv

    assert "Evidence ID,Title,Status" in evidence_csv.splitlines()[0]
    assert "Synthetic access review package evidence" in evidence_csv
    assert evidence_id in evidence_csv
    assert f"Action {action_code}" in evidence_csv

    assert manifest["schema_version"] == 1
    assert manifest["generator"] == "grc-nexus-audit-package"
    assert manifest["data_classification"] == "synthetic-demo"
    assert manifest["audit"]["audit_code"] == "AUD-PKG-01"
    assert manifest["organization_id"] == str(org_id)
    assert manifest["counts"] == {
        "controls": 1,
        "tests": 1,
        "findings": 1,
        "actions": 1,
        "evidence": 1,
    }
    assert set(manifest["files"]) == EXPECTED_FILES

    async with owner_session_factory() as session:
        events = list(
            await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.tenant_id == org_id,
                    AuditEvent.action == AuditAction.REPORT_EXPORTED.value,
                    AuditEvent.entity_type == "audit",
                    AuditEvent.entity_id == uuid.UUID(audit_id),
                )
            )
        )
    assert len(events) == 1
    metadata = events[0].safe_metadata
    assert metadata["report"] == "audit_package"
    assert metadata["report_format"] == "zip"
    assert metadata["audit_code"] == "AUD-PKG-01"
    assert metadata["findings"] == 1
    assert metadata["actions"] == 1
    assert metadata["evidence"] == 1


@pytest.mark.asyncio
async def test_audit_package_without_records_has_empty_sections(
    package_context: dict[str, object],
) -> None:
    client = package_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = package_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    auditor_id = str(phase1["memberships"][("synthetic-acme", "dev-acme-auditor")])
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")

    audit_id = await _create_audit(client, base, admin, auditor, auditor_id, "AUD-PKG-02")
    response = await client.get(f"{base}/audits/{audit_id}/package.zip", headers=admin)
    assert response.status_code == 200, response.text

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == EXPECTED_FILES
        pdf = archive.read("audit-summary.pdf")
        findings_lines = archive.read("findings.csv").decode("utf-8").strip().splitlines()
        actions_lines = archive.read("actions.csv").decode("utf-8").strip().splitlines()
        evidence_lines = archive.read("evidence.csv").decode("utf-8").strip().splitlines()
        manifest = json.loads(archive.read("manifest.json"))

    assert pdf.startswith(b"%PDF-1.4")
    assert b"No findings recorded" in pdf
    assert len(findings_lines) == 1
    assert len(actions_lines) == 1
    assert len(evidence_lines) == 1
    assert manifest["counts"] == {
        "controls": 0,
        "tests": 0,
        "findings": 0,
        "actions": 0,
        "evidence": 0,
    }
