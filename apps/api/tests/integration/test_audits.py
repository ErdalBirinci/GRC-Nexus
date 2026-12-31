"""PostgreSQL integration tests for Phase 5 audits, findings and actions."""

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
from app.modules.isms.models import Control

pytestmark = pytest.mark.integration


def headers(subject: str) -> dict[str, str]:
    return {"X-Dev-User": subject}


@pytest.fixture
async def audit_context(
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


async def _control_ids(
    session_factory: async_sessionmaker[AsyncSession], codes: tuple[str, ...]
) -> dict[str, str]:
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(Control.control_code, Control.id).where(Control.control_code.in_(codes))
            )
        ).all()
        return {code: str(control_id) for code, control_id in rows}


@pytest.mark.asyncio
async def test_audit_to_finding_and_action_workflow(
    audit_context: dict[str, object],
    owner_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = audit_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = audit_context["phase1"]
    assert isinstance(phase1, dict)
    org_id = phase1["organizations"]["synthetic-acme"]
    memberships = phase1["memberships"]
    member_id = str(memberships[("synthetic-acme", "dev-acme-member")])
    auditor_id = str(memberships[("synthetic-acme", "dev-acme-auditor")])
    controls = await _control_ids(owner_session_factory, ("ACME-CTL-001", "ACME-CTL-002"))
    control_1 = controls["ACME-CTL-001"]
    control_2 = controls["ACME-CTL-002"]
    base = f"/api/v1/organizations/{org_id}"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")

    # Permissions: member cannot read audits; auditor can manage audits.
    member_audits = await client.get(f"{base}/audits", headers=member)
    assert member_audits.status_code == 403
    member_create = await client.post(
        f"{base}/audits",
        headers=member,
        json={
            "audit_code": "AUD-NOPE",
            "title": "Not allowed",
            "audit_type": "internal",
            "scope": "None",
            "criteria": "None",
            "lead_auditor_membership_id": auditor_id,
            "planned_start": "2027-04-01",
            "planned_end": "2027-04-10",
        },
    )
    assert member_create.status_code == 403

    bad_dates = await client.post(
        f"{base}/audits",
        headers=admin,
        json={
            "audit_code": "AUD-BAD",
            "title": "Bad dates",
            "audit_type": "internal",
            "scope": "Synthetic scope",
            "criteria": "Synthetic criteria",
            "lead_auditor_membership_id": auditor_id,
            "planned_start": "2027-04-10",
            "planned_end": "2027-04-01",
        },
    )
    assert bad_dates.status_code == 422
    bad_member = await client.post(
        f"{base}/audits",
        headers=admin,
        json={
            "audit_code": "AUD-BAD2",
            "title": "Inactive owner",
            "audit_type": "internal",
            "scope": "Synthetic scope",
            "criteria": "Synthetic criteria",
            "lead_auditor_membership_id": str(phase1["users"]["dev-globex-admin"]),
            "planned_start": "2027-04-01",
            "planned_end": "2027-04-10",
        },
    )
    assert bad_member.status_code == 422

    created = await client.post(
        f"{base}/audits",
        headers=auditor,
        json={
            "audit_code": "aud-2027-01",
            "title": "Synthetic backup audit",
            "audit_type": "internal",
            "scope": "Synthetic backup monitoring control.",
            "criteria": "Synthetic internal baseline 2026.1.",
            "lead_auditor_membership_id": auditor_id,
            "planned_start": "2027-04-01",
            "planned_end": "2027-04-15",
        },
    )
    assert created.status_code == 201, created.text
    audit = created.json()
    audit_id = audit["id"]
    assert audit["audit_code"] == "AUD-2027-01"
    assert audit["status"] == "planned"
    assert audit["approval_status"] == "pending"
    assert audit["approval_note"] is None
    assert audit["approved_by"] is None
    assert audit["approved_at"] is None
    assert audit["lead_auditor"]["email"] == "auditor@synthetic-acme.test"
    assert audit["controls"] == []
    assert audit["tests"] == []
    assert audit["findings"] == []

    duplicate = await client.post(
        f"{base}/audits",
        headers=admin,
        json={
            "audit_code": "AUD-2027-01",
            "title": "Duplicate",
            "audit_type": "internal",
            "scope": "Synthetic",
            "criteria": "Synthetic",
            "lead_auditor_membership_id": auditor_id,
            "planned_start": "2027-04-01",
            "planned_end": "2027-04-15",
        },
    )
    assert duplicate.status_code == 409

    linked = await client.put(
        f"{base}/audits/{audit_id}/controls/{control_1}",
        headers=auditor,
        json={"notes": "Synthetic scope note."},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["test_status"] == "not_tested"
    assert linked.json()["control"]["control_code"] == "ACME-CTL-001"
    second_link = await client.put(
        f"{base}/audits/{audit_id}/controls/{control_2}", headers=admin, json={}
    )
    assert second_link.status_code == 200
    # A planned audit can remove an untested control.
    removable = await client.put(
        f"{base}/audits/{audit_id}/controls/{control_1}", headers=admin, json={}
    )
    assert removable.status_code == 200
    removed = await client.delete(f"{base}/audits/{audit_id}/controls/{control_1}", headers=admin)
    assert removed.status_code == 204
    relink = await client.put(
        f"{base}/audits/{audit_id}/controls/{control_1}", headers=admin, json={}
    )
    assert relink.status_code == 200

    # Tests require an in-progress audit.
    early_test = await client.post(
        f"{base}/audits/{audit_id}/tests",
        headers=auditor,
        json={
            "control_id": control_1,
            "test_objective": "Confirm access review",
            "test_procedure": "Inspect the synthetic access review record.",
            "result": "pass",
        },
    )
    assert early_test.status_code == 409

    # A new audit plan must be approved before the audit can start.
    early_start = await client.patch(
        f"{base}/audits/{audit_id}",
        headers=auditor,
        json={"status": "in_progress"},
    )
    assert early_start.status_code == 409
    assert early_start.json()["error"]["code"] == "audit_approval_required"

    approval_path = f"{base}/audits/{audit_id}/approval"
    member_approval = await client.post(
        approval_path, headers=member, json={"decision": "approved"}
    )
    assert member_approval.status_code == 403
    self_approval = await client.post(approval_path, headers=auditor, json={"decision": "approved"})
    assert self_approval.status_code == 403
    assert self_approval.json()["error"]["code"] == "self_approval_forbidden"
    reject_without_note = await client.post(
        approval_path, headers=admin, json={"decision": "rejected"}
    )
    assert reject_without_note.status_code == 422
    rejected = await client.post(
        approval_path,
        headers=admin,
        json={"decision": "rejected", "note": "Add the backup schedule to the scope."},
    )
    assert rejected.status_code == 200, rejected.text
    rejected_body = rejected.json()
    assert rejected_body["approval_status"] == "rejected"
    assert rejected_body["approval_note"] == "Add the backup schedule to the scope."
    assert rejected_body["approved_by"]["email"] == "admin@synthetic-acme.test"
    assert rejected_body["approved_at"] is not None
    repeat_decision = await client.post(approval_path, headers=admin, json={"decision": "approved"})
    assert repeat_decision.status_code == 409
    blocked_after_reject = await client.patch(
        f"{base}/audits/{audit_id}", headers=auditor, json={"status": "in_progress"}
    )
    assert blocked_after_reject.status_code == 409
    assert blocked_after_reject.json()["error"]["code"] == "audit_approval_required"

    resubmitted = await client.patch(
        f"{base}/audits/{audit_id}", headers=auditor, json={"resubmit_plan": True}
    )
    assert resubmitted.status_code == 200, resubmitted.text
    assert resubmitted.json()["approval_status"] == "pending"
    assert resubmitted.json()["approval_note"] is None
    assert resubmitted.json()["approved_by"] is None
    assert resubmitted.json()["approved_at"] is None
    repeat_resubmit = await client.patch(
        f"{base}/audits/{audit_id}", headers=auditor, json={"resubmit_plan": True}
    )
    assert repeat_resubmit.status_code == 409

    approved = await client.post(approval_path, headers=admin, json={"decision": "approved"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["approval_status"] == "approved"
    assert approved.json()["approval_note"] is None
    assert approved.json()["approved_by"]["email"] == "admin@synthetic-acme.test"
    # Editing the plan of an approved audit resets the decision.
    edited = await client.patch(
        f"{base}/audits/{audit_id}", headers=auditor, json={"scope": "Updated synthetic scope."}
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["approval_status"] == "pending"
    assert edited.json()["approved_by"] is None
    blocked_after_edit = await client.patch(
        f"{base}/audits/{audit_id}", headers=admin, json={"status": "in_progress"}
    )
    assert blocked_after_edit.status_code == 409
    reapproved = await client.post(approval_path, headers=admin, json={"decision": "approved"})
    assert reapproved.status_code == 200, reapproved.text
    assert reapproved.json()["approval_status"] == "approved"

    started = await client.patch(
        f"{base}/audits/{audit_id}",
        headers=auditor,
        json={"status": "in_progress"},
    )
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "in_progress"
    # In-progress audits cannot be deleted or reset to planned.
    reset = await client.patch(
        f"{base}/audits/{audit_id}", headers=admin, json={"status": "planned"}
    )
    assert reset.status_code == 409

    # Evidence for tests: create two evidence items, one for each control.
    evidence_1 = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={
            "title": "Synthetic access review sample",
            "owner_membership_id": auditor_id,
            "control_id": control_1,
        },
    )
    assert evidence_1.status_code == 201, evidence_1.text
    evidence_1_id = evidence_1.json()["id"]
    evidence_2 = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={
            "title": "Synthetic backup monitoring configuration",
            "owner_membership_id": auditor_id,
            "control_id": control_2,
        },
    )
    assert evidence_2.status_code == 201, evidence_2.text
    evidence_2_id = evidence_2.json()["id"]

    member_evidence = await client.post(
        f"{base}/evidence",
        headers=admin,
        json={
            "title": "Synthetic member action evidence",
            "owner_membership_id": member_id,
            "control_id": control_2,
        },
    )
    assert member_evidence.status_code == 201, member_evidence.text
    member_evidence_id = member_evidence.json()["id"]

    # The options endpoint is limited to callers with evidence.read, or to evidence they own.
    options_for_member = await client.get(f"{base}/action-evidence-options", headers=member)
    assert options_for_member.status_code == 200
    assert [item["id"] for item in options_for_member.json()["items"]] == [member_evidence_id]
    options_for_auditor = await client.get(f"{base}/action-evidence-options", headers=auditor)
    assert options_for_auditor.status_code == 200
    assert {item["id"] for item in options_for_auditor.json()["items"]} == {
        evidence_1_id,
        evidence_2_id,
        member_evidence_id,
    }
    options_for_admin = await client.get(f"{base}/action-evidence-options", headers=admin)
    assert options_for_admin.status_code == 200
    assert {item["id"] for item in options_for_admin.json()["items"]} == {
        evidence_1_id,
        evidence_2_id,
        member_evidence_id,
    }
    options_for_globex = await client.get(
        f"/api/v1/organizations/{phase1['organizations']['synthetic-globex']}"
        "/action-evidence-options",
        headers=headers("dev-globex-admin"),
    )
    assert options_for_globex.status_code == 200
    assert options_for_globex.json()["items"] == []

    wrong_evidence = await client.post(
        f"{base}/audits/{audit_id}/tests",
        headers=auditor,
        json={
            "control_id": control_2,
            "test_objective": "Confirm backup alerts",
            "test_procedure": "Inspect the synthetic alert configuration.",
            "result": "fail",
            "evidence_id": evidence_1_id,
        },
    )
    assert wrong_evidence.status_code == 422

    unlinked_control = await client.post(
        f"{base}/audits/{audit_id}/tests",
        headers=auditor,
        json={
            "control_id": str(phase1["users"]["dev-acme-member"]),
            "test_objective": "Unknown control",
            "test_procedure": "None",
        },
    )
    assert unlinked_control.status_code == 409

    recorded = await client.post(
        f"{base}/audits/{audit_id}/tests",
        headers=auditor,
        json={
            "control_id": control_1,
            "test_objective": "Confirm quarterly access reviews complete",
            "test_procedure": "Inspect the synthetic access review record.",
            "result": "pass",
            "notes": "Synthetic access review sample is complete.",
            "evidence_id": evidence_1_id,
        },
    )
    assert recorded.status_code == 201, recorded.text
    test = recorded.json()
    test_id = test["id"]
    assert test["result"] == "pass"
    assert test["tested_by"]["email"] == "auditor@synthetic-acme.test"
    assert test["tested_at"] is not None
    assert test["evidence"]["id"] == evidence_1_id
    assert test["evidence"]["title"] == "Synthetic access review sample"

    after_test = await client.get(f"{base}/audits/{audit_id}", headers=member)
    assert after_test.status_code == 403
    refreshed = await client.get(f"{base}/audits/{audit_id}", headers=auditor)
    assert refreshed.status_code == 200
    refreshed_body = refreshed.json()
    statuses = {
        item["control"]["control_code"]: item["test_status"] for item in refreshed_body["controls"]
    }
    assert statuses == {"ACME-CTL-001": "passed", "ACME-CTL-002": "not_tested"}
    assert refreshed_body["test_count"] == 1
    assert refreshed_body["control_count"] == 2

    # A control with a test cannot be removed from scope.
    remove_tested = await client.delete(
        f"{base}/audits/{audit_id}/controls/{control_1}", headers=admin
    )
    assert remove_tested.status_code == 409

    updated_test = await client.patch(
        f"{base}/audits/{audit_id}/tests/{test_id}",
        headers=auditor,
        json={"result": "fail", "notes": "Synthetic retest failed."},
    )
    assert updated_test.status_code == 200, updated_test.text
    assert updated_test.json()["result"] == "fail"
    assert updated_test.json()["evidence"]["id"] == evidence_1_id

    second_test = await client.post(
        f"{base}/audits/{audit_id}/tests",
        headers=auditor,
        json={
            "control_id": control_2,
            "test_objective": "Confirm backup failure alerts",
            "test_procedure": "Inspect the synthetic alert configuration.",
            "result": "fail",
            "evidence_id": evidence_2_id,
        },
    )
    assert second_test.status_code == 201, second_test.text

    # A test without a result does not replace the latest recorded control status.
    untested = await client.post(
        f"{base}/audits/{audit_id}/tests",
        headers=auditor,
        json={
            "control_id": control_1,
            "test_objective": "Prepare a follow-up walkthrough",
            "test_procedure": "Schedule the synthetic follow-up walkthrough.",
            "result": "not_tested",
        },
    )
    assert untested.status_code == 201, untested.text
    refreshed = await client.get(f"{base}/audits/{audit_id}", headers=auditor)
    assert refreshed.status_code == 200
    statuses = {
        item["control"]["control_code"]: item["test_status"]
        for item in refreshed.json()["controls"]
    }
    assert statuses == {"ACME-CTL-001": "failed", "ACME-CTL-002": "failed"}

    # Findings: member cannot create; auditor can.
    finding_payload = {
        "finding_code": "fnd-2027-01",
        "control_id": control_1,
        "title": "Access review evidence incomplete",
        "description": "Synthetic finding: the access review sample is incomplete.",
        "severity": "high",
        "root_cause": "Synthetic review checklist omitted one user group.",
        "owner_membership_id": member_id,
        "due_date": (datetime.now(UTC).date() + timedelta(days=20)).isoformat(),
    }
    member_finding = await client.post(
        f"{base}/audits/{audit_id}/findings", headers=member, json=finding_payload
    )
    assert member_finding.status_code == 403
    out_of_scope = await client.post(
        f"{base}/audits/{audit_id}/findings",
        headers=auditor,
        json={
            **finding_payload,
            "finding_code": "FND-SCOPE",
            "control_id": str(phase1["users"]["dev-acme-admin"]),
        },
    )
    assert out_of_scope.status_code == 422
    created_finding = await client.post(
        f"{base}/audits/{audit_id}/findings", headers=auditor, json=finding_payload
    )
    assert created_finding.status_code == 201, created_finding.text
    finding = created_finding.json()
    finding_id = finding["id"]
    assert finding["finding_code"] == "FND-2027-01"
    assert finding["status"] == "open"
    assert finding["severity"] == "high"
    assert finding["owner"]["email"] == "member@synthetic-acme.test"
    assert finding["action_count"] == 0
    assert finding["open_action_count"] == 0

    duplicate_finding = await client.post(
        f"{base}/audits/{audit_id}/findings", headers=auditor, json=finding_payload
    )
    assert duplicate_finding.status_code == 409

    # Finding transitions: cannot jump straight to closed; closure requires a note.
    direct_close = await client.patch(
        f"{base}/findings/{finding_id}",
        headers=auditor,
        json={"status": "closed", "closure_notes": "Synthetic closure."},
    )
    assert direct_close.status_code == 409
    cannot_edit = await client.patch(
        f"{base}/findings/{finding_id}", headers=member, json={"title": "Not allowed"}
    )
    assert cannot_edit.status_code == 403
    ready = await client.patch(
        f"{base}/findings/{finding_id}", headers=auditor, json={"status": "ready_for_closure"}
    )
    assert ready.status_code == 200, ready.text
    assert ready.json()["status"] == "ready_for_closure"
    no_note = await client.patch(
        f"{base}/findings/{finding_id}", headers=auditor, json={"status": "closed"}
    )
    assert no_note.status_code == 422
    note_only = await client.patch(
        f"{base}/findings/{finding_id}",
        headers=auditor,
        json={"closure_notes": "Closure notes without status."},
    )
    assert note_only.status_code == 422

    # Auditor has audit_program.manage but not action.manage.
    auditor_action = await client.post(
        f"{base}/findings/{finding_id}/actions",
        headers=auditor,
        json={
            "title": "Auditor action",
            "description": "Not allowed.",
            "owner_membership_id": member_id,
            "priority": "medium",
            "due_date": "2027-05-01",
        },
    )
    assert auditor_action.status_code == 403
    member_finding_action = await client.post(
        f"{base}/findings/{finding_id}/actions",
        headers=member,
        json={
            "title": "Member finding action",
            "description": "Not allowed without audit program management.",
            "owner_membership_id": member_id,
            "priority": "medium",
            "due_date": "2027-05-01",
        },
    )
    assert member_finding_action.status_code == 403

    action_due = (datetime.now(UTC).date() + timedelta(days=10)).isoformat()
    created_action = await client.post(
        f"{base}/findings/{finding_id}/actions",
        headers=admin,
        json={
            "title": "Update synthetic access review checklist",
            "description": "Add the missing user group to the synthetic review checklist.",
            "owner_membership_id": member_id,
            "priority": "high",
            "due_date": action_due,
        },
    )
    assert created_action.status_code == 201, created_action.text
    action = created_action.json()
    action_id = action["id"]
    assert action["action_code"].startswith("ACT-")
    assert action["source_type"] == "finding"
    assert action["finding"]["id"] == finding_id
    assert action["status"] == "open"
    assert action["progress_percent"] == 0
    assert action["due_state"] == "due_soon"
    assert action["owner"]["email"] == "member@synthetic-acme.test"

    # Another action assigned to the auditor cannot be updated by the member.
    other_action = await client.post(
        f"{base}/actions",
        headers=admin,
        json={
            "action_code": "ACT-OTHER",
            "title": "Synthetic other action",
            "description": "Assigned to the auditor.",
            "owner_membership_id": auditor_id,
            "priority": "low",
            "due_date": action_due,
        },
    )
    assert other_action.status_code == 201
    other_action_id = other_action.json()["id"]
    forbidden_progress = await client.patch(
        f"{base}/actions/{other_action_id}", headers=member, json={"progress_percent": 10}
    )
    assert forbidden_progress.status_code == 403
    auditor_cannot_update = await client.patch(
        f"{base}/actions/{other_action_id}", headers=auditor, json={"progress_percent": 10}
    )
    assert auditor_cannot_update.status_code == 403

    # Member owner can update progress and status, but not the action details.
    member_detail = await client.patch(
        f"{base}/actions/{action_id}", headers=member, json={"due_date": "2028-01-01"}
    )
    assert member_detail.status_code == 403
    progress = await client.patch(
        f"{base}/actions/{action_id}",
        headers=member,
        json={"status": "in_progress", "progress_percent": 50},
    )
    assert progress.status_code == 200, progress.text
    assert progress.json()["status"] == "in_progress"
    assert progress.json()["progress_percent"] == 50
    too_fast = await client.patch(
        f"{base}/actions/{action_id}", headers=member, json={"progress_percent": 100}
    )
    assert too_fast.status_code == 422

    comment = await client.post(
        f"{base}/actions/{action_id}/comments",
        headers=member,
        json={"comment": "Synthetic checklist update drafted."},
    )
    assert comment.status_code == 201, comment.text
    assert comment.json()["author"]["email"] == "member@synthetic-acme.test"

    # A member without evidence.read can link only evidence they own.
    hidden_evidence_link = await client.post(
        f"{base}/actions/{action_id}/evidence",
        headers=member,
        json={"evidence_id": evidence_2_id},
    )
    assert hidden_evidence_link.status_code == 422
    linked_evidence = await client.post(
        f"{base}/actions/{action_id}/evidence",
        headers=member,
        json={"evidence_id": member_evidence_id},
    )
    assert linked_evidence.status_code == 201, linked_evidence.text
    assert linked_evidence.json()["evidence"]["id"] == member_evidence_id
    duplicate_link = await client.post(
        f"{base}/actions/{action_id}/evidence",
        headers=member,
        json={"evidence_id": member_evidence_id},
    )
    assert duplicate_link.status_code == 409
    unlinked = await client.delete(
        f"{base}/actions/{action_id}/evidence/{member_evidence_id}", headers=member
    )
    assert unlinked.status_code == 204
    relinked = await client.post(
        f"{base}/actions/{action_id}/evidence",
        headers=member,
        json={"evidence_id": member_evidence_id},
    )
    assert relinked.status_code == 201

    # Finding closure is blocked while corrective actions remain open.
    blocked_close = await client.patch(
        f"{base}/findings/{finding_id}",
        headers=auditor,
        json={"status": "closed", "closure_notes": "Synthetic closure review."},
    )
    assert blocked_close.status_code == 409

    # Completion needs a second person: the owner submits, an approver decides.
    direct_complete = await client.patch(
        f"{base}/actions/{action_id}",
        headers=member,
        json={"status": "completed", "progress_percent": 100},
    )
    assert direct_complete.status_code == 409
    submitted = await client.patch(
        f"{base}/actions/{action_id}",
        headers=member,
        json={"status": "pending_approval", "progress_percent": 100},
    )
    assert submitted.status_code == 200, submitted.text
    submitted_body = submitted.json()
    assert submitted_body["status"] == "pending_approval"
    assert submitted_body["completed_at"] is None
    assert submitted_body["closure_requested_by"]["email"] == "member@synthetic-acme.test"
    assert submitted_body["closure_requested_at"] is not None
    assert submitted_body["closure_decided_by"] is None
    locked_edit = await client.patch(
        f"{base}/actions/{action_id}", headers=admin, json={"title": "Synthetic late edit"}
    )
    assert locked_edit.status_code == 409
    member_cannot_approve = await client.post(
        f"{base}/actions/{action_id}/closure-approval",
        headers=member,
        json={"decision": "approved"},
    )
    assert member_cannot_approve.status_code == 403
    pending_close = await client.patch(
        f"{base}/findings/{finding_id}",
        headers=auditor,
        json={"status": "closed", "closure_notes": "Synthetic closure review."},
    )
    assert pending_close.status_code == 409

    approved_closure = await client.post(
        f"{base}/actions/{action_id}/closure-approval",
        headers=admin,
        json={"decision": "approved", "note": "Synthetic closure checks passed."},
    )
    assert approved_closure.status_code == 200, approved_closure.text
    approved_body = approved_closure.json()
    assert approved_body["status"] == "completed"
    assert approved_body["completed_at"] is not None
    assert approved_body["due_state"] == "not_applicable"
    assert approved_body["closure_decided_by"]["email"] == "admin@synthetic-acme.test"
    assert approved_body["closure_note"] == "Synthetic closure checks passed."
    repeat_decision = await client.post(
        f"{base}/actions/{action_id}/closure-approval",
        headers=admin,
        json={"decision": "approved"},
    )
    assert repeat_decision.status_code == 409
    terminal_edit = await client.patch(
        f"{base}/actions/{action_id}", headers=admin, json={"status": "in_progress"}
    )
    assert terminal_edit.status_code == 409

    # The submitter cannot decide, and a rejection returns the action to in progress.
    submitted_by_admin = await client.patch(
        f"{base}/actions/{other_action_id}",
        headers=admin,
        json={"status": "pending_approval", "progress_percent": 100},
    )
    assert submitted_by_admin.status_code == 200, submitted_by_admin.text
    self_approval = await client.post(
        f"{base}/actions/{other_action_id}/closure-approval",
        headers=admin,
        json={"decision": "approved"},
    )
    assert self_approval.status_code == 403
    assert self_approval.json()["error"]["code"] == "self_approval_forbidden"
    reject_without_note = await client.post(
        f"{base}/actions/{other_action_id}/closure-approval",
        headers=auditor,
        json={"decision": "rejected"},
    )
    assert reject_without_note.status_code == 422
    rejected_closure = await client.post(
        f"{base}/actions/{other_action_id}/closure-approval",
        headers=auditor,
        json={"decision": "rejected", "note": "Synthetic evidence is not attached yet."},
    )
    assert rejected_closure.status_code == 200, rejected_closure.text
    rejected_body = rejected_closure.json()
    assert rejected_body["status"] == "in_progress"
    assert rejected_body["completed_at"] is None
    assert rejected_body["closure_decided_by"]["email"] == "auditor@synthetic-acme.test"
    assert rejected_body["closure_note"] == "Synthetic evidence is not attached yet."
    resubmitted = await client.patch(
        f"{base}/actions/{other_action_id}",
        headers=admin,
        json={"status": "pending_approval"},
    )
    assert resubmitted.status_code == 200, resubmitted.text
    assert resubmitted.json()["closure_decided_by"] is None
    assert resubmitted.json()["closure_note"] is None

    closed = await client.patch(
        f"{base}/findings/{finding_id}",
        headers=auditor,
        json={"status": "closed", "closure_notes": "Synthetic closure review passed."},
    )
    assert closed.status_code == 200, closed.text
    closed_body = closed.json()
    assert closed_body["status"] == "closed"
    assert closed_body["closure_notes"] == "Synthetic closure review passed."
    assert closed_body["closed_by"]["email"] == "auditor@synthetic-acme.test"
    assert closed_body["closed_at"] is not None
    assert closed_body["open_action_count"] == 0
    closed_action = await client.post(
        f"{base}/findings/{finding_id}/actions",
        headers=admin,
        json={
            "title": "Closed finding action",
            "description": "Not allowed.",
            "owner_membership_id": member_id,
            "priority": "low",
            "due_date": action_due,
        },
    )
    assert closed_action.status_code == 409

    reopened = await client.patch(
        f"{base}/findings/{finding_id}", headers=auditor, json={"status": "open"}
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "open"
    assert reopened.json()["closure_notes"] is None
    assert reopened.json()["closed_at"] is None
    assert reopened.json()["closed_by"] is None

    completed_audit = await client.patch(
        f"{base}/audits/{audit_id}", headers=auditor, json={"status": "completed"}
    )
    assert completed_audit.status_code == 200, completed_audit.text
    assert completed_audit.json()["status"] == "completed"
    late_control = await client.put(
        f"{base}/audits/{audit_id}/controls/{control_1}", headers=admin, json={}
    )
    assert late_control.status_code == 409

    listed_actions = await client.get(f"{base}/actions", headers=member)
    assert listed_actions.status_code == 200
    actions_by_id = {item["id"]: item for item in listed_actions.json()["items"]}
    assert actions_by_id[action_id]["progress_percent"] == 100
    assert actions_by_id[action_id]["evidence_links"][0]["evidence"]["id"] == member_evidence_id
    assert (
        actions_by_id[action_id]["comments"][0]["comment"] == "Synthetic checklist update drafted."
    )
    assert any(item["due_state"] == "scheduled" for item in listed_actions.json()["items"])

    async with owner_session_factory() as session:
        events = list(await session.scalars(select(AuditEvent)))
        actions = {event.action for event in events}
        assert {
            AuditAction.AUDIT_CREATED.value,
            AuditAction.AUDIT_UPDATED.value,
            AuditAction.AUDIT_CONTROL_LINKED.value,
            AuditAction.AUDIT_CONTROL_UNLINKED.value,
            AuditAction.AUDIT_TEST_RECORDED.value,
            AuditAction.AUDIT_TEST_UPDATED.value,
            AuditAction.FINDING_CREATED.value,
            AuditAction.ACTION_CLOSURE_DECIDED.value,
            AuditAction.FINDING_UPDATED.value,
            AuditAction.FINDING_CLOSED.value,
            AuditAction.FINDING_REOPENED.value,
            AuditAction.ACTION_CREATED.value,
            AuditAction.ACTION_UPDATED.value,
            AuditAction.ACTION_COMMENT_ADDED.value,
            AuditAction.ACTION_EVIDENCE_LINKED.value,
            AuditAction.ACTION_EVIDENCE_UNLINKED.value,
        } <= actions
        assert all(
            "Synthetic closure review" not in str(event.safe_metadata)
            and "Synthetic checklist update drafted" not in str(event.safe_metadata)
            and "Inspect the synthetic access review record" not in str(event.safe_metadata)
            for event in events
        )


@pytest.mark.asyncio
async def test_audit_tenant_isolation_seed_and_due_states(
    audit_context: dict[str, object],
) -> None:
    client = audit_context["client"]
    assert isinstance(client, httpx.AsyncClient)
    phase1 = audit_context["phase1"]
    assert isinstance(phase1, dict)
    acme = phase1["organizations"]["synthetic-acme"]
    globex = phase1["organizations"]["synthetic-globex"]
    acme_base = f"/api/v1/organizations/{acme}"
    globex_base = f"/api/v1/organizations/{globex}"
    admin = headers("dev-acme-admin")
    auditor = headers("dev-acme-auditor")
    member = headers("dev-acme-member")
    globex_admin = headers("dev-globex-admin")

    acme_audits = await client.get(f"{acme_base}/audits", headers=auditor)
    assert acme_audits.status_code == 200
    acme_items = acme_audits.json()["items"]
    assert [item["audit_code"] for item in acme_items] == ["ACME-AUD-001"]
    assert acme_items[0]["status"] == "in_progress"
    assert acme_items[0]["control_count"] == 2
    assert acme_items[0]["test_count"] == 2
    assert acme_items[0]["finding_count"] == 1
    assert acme_items[0]["open_finding_count"] == 1
    acme_audit_id = acme_items[0]["id"]

    detail = await client.get(f"{acme_base}/audits/{acme_audit_id}", headers=auditor)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["findings"][0]["finding_code"] == "ACME-FND-001"
    assert detail_body["findings"][0]["open_action_count"] == 1
    assert {test["result"] for test in detail_body["tests"]} == {"pass", "fail"}

    globex_audits = await client.get(f"{globex_base}/audits", headers=globex_admin)
    assert globex_audits.status_code == 200
    assert [item["audit_code"] for item in globex_audits.json()["items"]] == ["GLX-AUD-001"]
    assert len(globex_audits.json()["items"]) == 1

    cross_detail = await client.get(f"{globex_base}/audits/{acme_audit_id}", headers=globex_admin)
    assert cross_detail.status_code == 404
    cross_path = await client.get(f"{globex_base}/audits/{acme_audit_id}", headers=admin)
    assert cross_path.status_code == 403
    globex_audit_id = globex_audits.json()["items"][0]["id"]
    globex_detail = await client.get(
        f"{globex_base}/audits/{globex_audit_id}", headers=globex_admin
    )
    assert globex_detail.status_code == 200
    assert globex_detail.json()["findings"] == []

    acme_actions = await client.get(f"{acme_base}/actions", headers=member)
    assert acme_actions.status_code == 200
    assert [item["action_code"] for item in acme_actions.json()["items"]] == ["ACT-0001"]
    assert acme_actions.json()["items"][0]["due_state"] == "scheduled"
    assert acme_actions.json()["items"][0]["comments"][0]["comment"].startswith("Drafted")
    acme_action_id = acme_actions.json()["items"][0]["id"]

    globex_actions = await client.get(f"{globex_base}/actions", headers=globex_admin)
    assert globex_actions.status_code == 200
    assert globex_actions.json()["items"] == []
    cross_action = await client.patch(
        f"{globex_base}/actions/{acme_action_id}",
        headers=globex_admin,
        json={"progress_percent": 50},
    )
    assert cross_action.status_code == 404
    cross_action_evidence = await client.post(
        f"{globex_base}/actions/{acme_action_id}/evidence",
        headers=globex_admin,
        json={"evidence_id": str(phase1["users"]["dev-globex-admin"])},
    )
    assert cross_action_evidence.status_code == 404

    # Overdue and completed due states.
    today = datetime.now(UTC).date()
    overdue = await client.post(
        f"{globex_base}/actions",
        headers=globex_admin,
        json={
            "action_code": "GLX-ACT-OVERDUE",
            "title": "Synthetic overdue action",
            "description": "Synthetic overdue action for due-date views.",
            "owner_membership_id": str(
                phase1["memberships"][("synthetic-globex", "dev-globex-member")]
            ),
            "priority": "high",
            "due_date": (today - timedelta(days=2)).isoformat(),
        },
    )
    assert overdue.status_code == 201, overdue.text
    assert overdue.json()["due_state"] == "overdue"
    submitted = await client.patch(
        f"{globex_base}/actions/{overdue.json()['id']}",
        headers=headers("dev-globex-member"),
        json={"status": "pending_approval", "progress_percent": 100},
    )
    assert submitted.status_code == 200, submitted.text
    done = await client.post(
        f"{globex_base}/actions/{overdue.json()['id']}/closure-approval",
        headers=globex_admin,
        json={"decision": "approved"},
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"
    assert done.json()["due_state"] == "not_applicable"

    # Members can create manual actions only for themselves.
    member_self = await client.post(
        f"{acme_base}/actions",
        headers=member,
        json={
            "title": "Synthetic self action",
            "description": "Created by the member for themselves.",
            "owner_membership_id": str(
                phase1["memberships"][("synthetic-acme", "dev-acme-member")]
            ),
            "priority": "low",
            "due_date": (today + timedelta(days=60)).isoformat(),
        },
    )
    assert member_self.status_code == 201, member_self.text
    assert member_self.json()["source_type"] == "manual"
    assert member_self.json()["due_state"] == "scheduled"
    member_other = await client.post(
        f"{acme_base}/actions",
        headers=member,
        json={
            "title": "Synthetic other action",
            "description": "Not allowed for another owner.",
            "owner_membership_id": str(
                phase1["memberships"][("synthetic-acme", "dev-acme-auditor")]
            ),
            "priority": "low",
            "due_date": (today + timedelta(days=60)).isoformat(),
        },
    )
    assert member_other.status_code == 403

    # Seeded audit data remains consistent when editing its link notes.
    updated = await client.patch(
        f"{acme_base}/audits/{acme_audit_id}",
        headers=admin,
        json={"title": "Synthetic access and backup audit (updated)"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"].endswith("(updated)")
    assert updated.json()["planned_start"] == date(2027, 2, 1).isoformat()
