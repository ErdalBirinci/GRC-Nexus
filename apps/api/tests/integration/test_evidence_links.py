"""PostgreSQL integration tests for evidence links."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.audit import AuditEvent
from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app
from app.modules.audits.models import Audit
from app.modules.isms.models import Control, Requirement
from app.modules.privacy.models import ProcessingActivity
from app.modules.risks.models import Risk

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def evidence_link_context(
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


async def _target_ids(
    owner_sessions: async_sessionmaker[AsyncSession],
) -> dict[str, str]:
    async with owner_sessions() as session:
        risk_id = await session.scalar(select(Risk.id).where(Risk.risk_code == "ACME-RSK-001"))
        activity_id = await session.scalar(
            select(ProcessingActivity.id).where(ProcessingActivity.activity_code == "HR-PROC-001")
        )
        audit_id = await session.scalar(select(Audit.id).where(Audit.audit_code == "ACME-AUD-001"))
        globex_risk_id = await session.scalar(
            select(Risk.id).where(Risk.risk_code == "GLX-RSK-001")
        )
        control_id = await session.scalar(
            select(Control.id).where(Control.control_code == "ACME-CTL-001")
        )
        globex_control_id = await session.scalar(
            select(Control.id).where(Control.control_code == "GLX-CTL-001")
        )
        requirement_id = await session.scalar(select(Requirement.id).limit(1))
    assert (
        risk_id
        and activity_id
        and audit_id
        and globex_risk_id
        and control_id
        and globex_control_id
        and requirement_id
    )
    return {
        "risk": str(risk_id),
        "processing_activity": str(activity_id),
        "audit": str(audit_id),
        "control": str(control_id),
        "requirement": str(requirement_id),
        "globex_risk": str(globex_risk_id),
        "globex_control": str(globex_control_id),
    }


async def test_evidence_links_crud_permissions_and_tenant_scope(
    evidence_link_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = evidence_link_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = evidence_link_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = str(phase1["organizations"]["synthetic-acme"])
    globex_id = str(phase1["organizations"]["synthetic-globex"])
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    targets = await _target_ids(owner_session_factory)

    created_evidence = await client.post(
        f"/api/v1/organizations/{org_id}/evidence",
        headers=admin,
        json={"title": "Synthetic linked evidence"},
    )
    assert created_evidence.status_code == 201, created_evidence.text
    evidence_id = created_evidence.json()["id"]
    back = f"/api/v1/organizations/{org_id}/evidence/{evidence_id}/links"

    vendor = await client.post(
        f"/api/v1/vendors?organization_id={org_id}",
        headers=admin,
        json={
            "vendor_code": "LINK-VEND-001",
            "name": "Synthetic linked vendor",
            "criticality": "high",
        },
    )
    assert vendor.status_code == 201, vendor.text
    target_ids = {
        "risk": targets["risk"],
        "vendor": vendor.json()["id"],
        "processing_activity": targets["processing_activity"],
        "audit": targets["audit"],
        "control": targets["control"],
        "requirement": targets["requirement"],
    }

    linked_ids: list[str] = []
    for entity_type, entity_id in target_ids.items():
        response = await client.post(
            back,
            headers=admin,
            json={"entity_type": entity_type, "entity_id": entity_id},
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["entity_type"] == entity_type
        assert body["entity_id"] == entity_id
        assert body["linked_by"]["email"] == "admin@synthetic-acme.test"
        assert "storage_key" not in response.text
        linked_ids.append(body["id"])

    duplicate = await client.post(
        back,
        headers=admin,
        json={"entity_type": "risk", "entity_id": target_ids["risk"]},
    )
    assert duplicate.status_code == 409

    member_add = await client.post(
        back,
        headers=member,
        json={"entity_type": "risk", "entity_id": target_ids["risk"]},
    )
    assert member_add.status_code == 403

    cross_tenant = await client.post(
        back,
        headers=admin,
        json={"entity_type": "risk", "entity_id": targets["globex_risk"]},
    )
    assert cross_tenant.status_code == 422
    cross_tenant_control = await client.post(
        back,
        headers=admin,
        json={"entity_type": "control", "entity_id": targets["globex_control"]},
    )
    assert cross_tenant_control.status_code == 422
    missing_requirement = await client.post(
        back,
        headers=admin,
        json={"entity_type": "requirement", "entity_id": str(uuid.uuid4())},
    )
    assert missing_requirement.status_code == 422
    unknown = await client.post(
        back,
        headers=admin,
        json={"entity_type": "risk", "entity_id": str(uuid.uuid4())},
    )
    assert unknown.status_code == 422

    listed = await client.get(back, headers=auditor)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["items"]) == 6

    missing_evidence = await client.get(
        f"/api/v1/organizations/{org_id}/evidence/{uuid.uuid4()}/links", headers=admin
    )
    assert missing_evidence.status_code == 404
    wrong_org = await client.get(
        f"/api/v1/organizations/{globex_id}/evidence/{evidence_id}/links", headers=admin
    )
    assert wrong_org.status_code == 403

    auditor_delete = await client.delete(f"{back}/{linked_ids[0]}", headers=auditor)
    assert auditor_delete.status_code == 403
    deleted = await client.delete(f"{back}/{linked_ids[0]}", headers=admin)
    assert deleted.status_code == 204
    missing_link = await client.delete(f"{back}/{linked_ids[0]}", headers=admin)
    assert missing_link.status_code == 404

    listed_after = await client.get(back, headers=auditor)
    assert listed_after.status_code == 200
    assert len(listed_after.json()["items"]) == 5
    member_list = await client.get(back, headers=member)
    assert member_list.status_code == 403

    async with owner_session_factory() as session:
        actions = list(
            await session.scalars(
                select(AuditEvent.action).where(
                    AuditEvent.entity_id == uuid.UUID(evidence_id),
                    AuditEvent.action.in_(("evidence.link_added", "evidence.link_removed")),
                )
            )
        )
    assert actions.count("evidence.link_added") == 6
    assert actions.count("evidence.link_removed") == 1
