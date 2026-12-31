"""PostgreSQL integration tests for compliance mapping coverage."""

import base64
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.compliance.catalog import (
    COMPLIANCE_OBLIGATION_SPECS,
    OBLIGATION_FRAMEWORK_CODES,
)
from app.modules.identity.models import Permission, RolePermission
from app.seed import SEED_MANIFESTS, run_all_seeds

pytestmark = pytest.mark.integration

SYNTHETIC_EVIDENCE = base64.b64encode(b"Synthetic evidence for compliance coverage test.\n").decode(
    "ascii"
)


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def compliance_context(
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


def _item_by_code(payload: dict[str, object], requirement_code: str) -> dict[str, object]:
    items = payload["items"]
    assert isinstance(items, list)
    for item in items:
        assert isinstance(item, dict)
        if item["requirement_code"] == requirement_code:
            return item
    raise AssertionError(f"Requirement {requirement_code} was not found in coverage items.")


async def test_seeded_obligation_catalog_and_baseline_coverage(
    compliance_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = compliance_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = compliance_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_base = f"/api/v1/organizations/{org_a}"
    member = headers("dev-acme-member")
    admin = headers("dev-acme-admin")

    second_run = await run_all_seeds(owner_session_factory)
    assert [outcome.status for outcome in second_run] == ["already_applied"] * len(SEED_MANIFESTS)

    frameworks = await client.get(f"{acme_base}/frameworks", headers=member)
    assert frameworks.status_code == 200, frameworks.text
    by_code = {item["code"]: item for item in frameworks.json()["items"]}
    expected_counts = {"gdpr-obligations": 9, "kvkk-obligations": 8, "nis2-obligations": 7}
    for code in OBLIGATION_FRAMEWORK_CODES:
        assert code in by_code
        assert by_code[code]["requirement_count"] == expected_counts[code]
        assert "not legal advice" in by_code[code]["license_notes"].lower()

    coverage = await client.get(f"{acme_base}/compliance/coverage", headers=member)
    assert coverage.status_code == 200, coverage.text
    payload = coverage.json()
    summary = payload["summary"]
    assert summary == {
        "total_obligations": len(COMPLIANCE_OBLIGATION_SPECS),
        "covered": 0,
        "partial": 0,
        "gap": len(COMPLIANCE_OBLIGATION_SPECS),
        "coverage_percent": 0.0,
    }
    assert {item["framework_code"] for item in payload["items"]} == set(OBLIGATION_FRAMEWORK_CODES)
    framework_totals = {item["framework_code"]: item["total"] for item in payload["frameworks"]}
    assert framework_totals == expected_counts

    gdpr_art32 = _item_by_code(payload, "GDPR-ART32")
    assert gdpr_art32["framework_code"] == "gdpr-obligations"
    assert gdpr_art32["status"] == "gap"
    assert gdpr_art32["suggestion"] == (
        "No controls are mapped to the linked ISO requirements. Map an implemented control."
    )
    mapped_codes = {item["requirement_code"] for item in gdpr_art32["mapped_requirements"]}
    assert {"A.5.1", "A.8.2", "A.8.24"} <= mapped_codes
    assert all(
        item["framework_code"] == "iso-27001-2022" for item in gdpr_art32["mapped_requirements"]
    )
    assert gdpr_art32["mapped_controls"] == []
    assert gdpr_art32["control_count"] == 0
    assert gdpr_art32["evidence_count"] == 0
    assert gdpr_art32["source_reference"] == "Regulation (EU) 2016/679, Article 32"

    filtered = await client.get(
        f"{acme_base}/compliance/coverage",
        headers=member,
        params={"framework_code": "kvkk-obligations"},
    )
    assert filtered.status_code == 200, filtered.text
    filtered_payload = filtered.json()
    assert len(filtered_payload["items"]) == expected_counts["kvkk-obligations"]
    assert all(item["framework_code"] == "kvkk-obligations" for item in filtered_payload["items"])
    assert len(filtered_payload["frameworks"]) == 1

    unknown = await client.get(
        f"{acme_base}/compliance/coverage",
        headers=member,
        params={"framework_code": "not-a-framework"},
    )
    assert unknown.status_code == 200
    assert unknown.json()["items"] == []
    assert unknown.json()["summary"]["total_obligations"] == 0

    mappings = await client.get(
        f"{acme_base}/cross-framework-mappings",
        headers=admin,
        params={"status": "approved", "page_size": 100},
    )
    assert mappings.status_code == 200, mappings.text
    expected_mapping_count = sum(
        len(obligation.mappings) for obligation in COMPLIANCE_OBLIGATION_SPECS
    )
    assert mappings.json()["total"] == expected_mapping_count
    assert mappings.json()["items"][0]["status"] == "approved"

    globex_coverage = await client.get(
        f"/api/v1/organizations/{org_b}/compliance/coverage", headers=headers("dev-globex-admin")
    )
    assert globex_coverage.status_code == 200
    assert globex_coverage.json()["summary"]["total_obligations"] == len(
        COMPLIANCE_OBLIGATION_SPECS
    )


async def test_coverage_transitions_with_control_evidence_and_tenant_isolation(
    compliance_context: dict[str, object],
) -> None:
    client = compliance_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = compliance_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    org_b = phase1["organizations"]["synthetic-globex"]
    acme_base = f"/api/v1/organizations/{org_a}"
    globex_base = f"/api/v1/organizations/{org_b}"
    admin = headers("dev-acme-admin")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")
    iso_access_requirement = phase1["requirements"]["A.8.2"]

    async def coverage_for(base: str, auth: dict[str, str]) -> dict[str, object]:
        response = await client.get(f"{base}/compliance/coverage", headers=auth)
        assert response.status_code == 200, response.text
        payload: dict[str, object] = response.json()
        return payload

    cross_tenant = await client.get(f"{globex_base}/compliance/coverage", headers=admin)
    assert cross_tenant.status_code == 403
    globex_cross_tenant = await client.get(
        f"{acme_base}/compliance/coverage", headers=headers("dev-globex-member")
    )
    assert globex_cross_tenant.status_code == 403

    control = await client.post(
        f"{acme_base}/controls",
        headers=admin,
        json={
            "control_code": "ACME-ISO-A82",
            "title": "Privileged access hardening",
            "implementation_status": "planned",
        },
    )
    assert control.status_code == 201, control.text
    control_id = control.json()["id"]

    mapping = await client.put(
        f"{acme_base}/controls/{control_id}/requirements/{iso_access_requirement}",
        headers=admin,
        json={
            "mapping_type": "direct",
            "rationale": "Synthetic mapping for the compliance coverage test.",
            "confidence": "high",
        },
    )
    assert mapping.status_code == 200, mapping.text

    planned_payload = await coverage_for(acme_base, member)
    gdpr_art32 = _item_by_code(planned_payload, "GDPR-ART32")
    assert gdpr_art32["status"] == "gap"
    assert gdpr_art32["suggestion"] == "Implement the mapped controls: ACME-ISO-A82."
    assert gdpr_art32["mapped_controls"] == [
        {
            "id": control_id,
            "control_code": "ACME-ISO-A82",
            "title": "Privileged access hardening",
            "implementation_status": "planned",
        }
    ]
    assert gdpr_art32["control_count"] == 1
    assert gdpr_art32["implemented_control_count"] == 0
    nis2_art21 = _item_by_code(planned_payload, "NIS2-ART21")
    assert [item["control_code"] for item in nis2_art21["mapped_controls"]] == ["ACME-ISO-A82"]
    unaffected = _item_by_code(planned_payload, "GDPR-ART30")
    assert unaffected["status"] == "gap"
    assert unaffected["mapped_controls"] == []

    update = await client.patch(
        f"{acme_base}/controls/{control_id}",
        headers=admin,
        json={"implementation_status": "implemented"},
    )
    assert update.status_code == 200, update.text

    implemented_payload = await coverage_for(acme_base, member)
    gdpr_art32 = _item_by_code(implemented_payload, "GDPR-ART32")
    assert gdpr_art32["status"] == "partial"
    assert gdpr_art32["suggestion"] == (
        "Attach evidence to the implemented controls: ACME-ISO-A82."
    )
    assert gdpr_art32["implemented_control_count"] == 1
    assert gdpr_art32["evidence_count"] == 0

    evidence = await client.post(
        f"{acme_base}/evidence",
        headers=admin,
        json={
            "title": "Privileged access review output",
            "control_id": control_id,
        },
    )
    assert evidence.status_code == 201, evidence.text
    evidence_id = evidence.json()["id"]
    version = await client.post(
        f"{acme_base}/evidence/{evidence_id}/versions",
        headers=admin,
        json={
            "filename": "access-review.txt",
            "content_type": "text/plain",
            "content_base64": SYNTHETIC_EVIDENCE,
        },
    )
    assert version.status_code == 201, version.text
    assert version.json()["status"] == "submitted"

    submitted_payload = await coverage_for(acme_base, member)
    gdpr_art32 = _item_by_code(submitted_payload, "GDPR-ART32")
    assert gdpr_art32["status"] == "partial"
    assert gdpr_art32["suggestion"] == (
        "Review the evidence attached to the implemented controls: ACME-ISO-A82."
    )
    assert gdpr_art32["evidence_count"] == 1
    assert gdpr_art32["reviewed_evidence_count"] == 0

    review = await client.post(
        f"{acme_base}/evidence/{evidence_id}/review",
        headers=admin,
        json={"decision": "reviewed", "note": "Synthetic evidence reviewed."},
    )
    assert review.status_code == 200, review.text

    covered_payload = await coverage_for(acme_base, member)
    covered_codes = ("GDPR-ART32", "KVKK-ART6", "KVKK-ART12", "NIS2-ART21")
    for code in covered_codes:
        item = _item_by_code(covered_payload, code)
        assert item["status"] == "covered", code
        assert item["evidence_count"] == 1, code
        assert item["reviewed_evidence_count"] == 1, code
        assert item["suggestion"] == (
            "Obligation is covered by implemented controls with reviewed evidence."
        )
    access_obligation = _item_by_code(covered_payload, "NIS2-ART21-ACCESS")
    assert access_obligation["status"] == "gap"
    assert access_obligation["mapped_controls"] == []
    summary = covered_payload["summary"]
    assert summary["covered"] == len(covered_codes)
    assert summary["partial"] == 0
    assert summary["gap"] == len(COMPLIANCE_OBLIGATION_SPECS) - len(covered_codes)
    assert summary["coverage_percent"] > 0.0

    globex_payload = await coverage_for(globex_base, globex_admin)
    globex_art32 = _item_by_code(globex_payload, "GDPR-ART32")
    assert globex_art32["status"] == "gap"
    assert globex_art32["mapped_controls"] == []
    assert globex_art32["suggestion"] == (
        "No controls are mapped to the linked ISO requirements. Map an implemented control."
    )
    assert globex_payload["summary"]["covered"] == 0


async def test_coverage_requires_framework_read_permission(
    compliance_context: dict[str, object],
    phase1_data: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = compliance_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = compliance_context["phase1"]
    assert isinstance(phase1, dict)
    org_a = phase1["organizations"]["synthetic-acme"]
    acme_base = f"/api/v1/organizations/{org_a}"
    roles = phase1["roles"]
    assert isinstance(roles, dict)
    member_role_id = roles[("synthetic-acme", "Member")]

    async with owner_session_factory() as session:
        permission_id = await session.scalar(
            select(Permission.id).where(Permission.code == "framework.read")
        )
        assert permission_id is not None
        await session.execute(
            delete(RolePermission).where(
                RolePermission.role_id == member_role_id,
                RolePermission.permission_id == permission_id,
            )
        )
        await session.commit()

    denied = await client.get(
        f"{acme_base}/compliance/coverage", headers=headers("dev-acme-member")
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"

    auditor = await client.get(
        f"{acme_base}/compliance/coverage", headers=headers("dev-acme-auditor")
    )
    assert auditor.status_code == 200, auditor.text
