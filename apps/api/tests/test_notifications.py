import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from app.modules.notifications.router import router
from app.modules.notifications.schemas import (
    ApprovalCreate,
    ApprovalDecision,
    ApprovalDecisionChoice,
    ApprovalResourceType,
)


def test_approval_create_trims_fields_and_rejects_invalid_values() -> None:
    payload = ApprovalCreate(
        resource_type="document",
        resource_id="00000000-0000-4000-8000-000000000001",
        title="  Approve synthetic policy  ",
        reason="  Required for the release gate.  ",
    )
    assert payload.title == "Approve synthetic policy"
    assert payload.reason == "Required for the release gate."
    assert payload.resource_type is ApprovalResourceType.DOCUMENT

    with pytest.raises(ValidationError):
        ApprovalCreate(
            resource_type="unknown",
            resource_id="00000000-0000-4000-8000-000000000001",
            title="Title",
            reason="Reason",
        )
    with pytest.raises(ValidationError):
        ApprovalCreate(
            resource_type="asset",
            resource_id="00000000-0000-4000-8000-000000000001",
            title="   ",
            reason="Reason",
        )
    with pytest.raises(ValidationError):
        ApprovalCreate(
            resource_type="asset",
            resource_id="00000000-0000-4000-8000-000000000001",
            title="Title",
            reason="",
        )


def test_approval_decision_requires_final_choice_and_note() -> None:
    payload = ApprovalDecision(decision="approved", note="  Synthetic approval note.  ")
    assert payload.decision is ApprovalDecisionChoice.APPROVED
    assert payload.note == "Synthetic approval note."

    with pytest.raises(ValidationError):
        ApprovalDecision(decision="pending", note="Note")
    with pytest.raises(ValidationError):
        ApprovalDecision(decision="rejected", note="   ")


def test_notification_and_approval_router_paths() -> None:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    paths = app.openapi()["paths"]
    assert set(paths) == {
        "/api/v1/notifications",
        "/api/v1/notifications/read-all",
        "/api/v1/notifications/{notification_id}/read",
        "/api/v1/approvals",
        "/api/v1/approvals/{approval_id}/decision",
    }
    assert set(paths["/api/v1/notifications"]) == {"get"}
    assert set(paths["/api/v1/notifications/read-all"]) == {"post"}
    assert set(paths["/api/v1/notifications/{notification_id}/read"]) == {"post"}
    assert set(paths["/api/v1/approvals"]) == {"get", "post"}
    assert set(paths["/api/v1/approvals/{approval_id}/decision"]) == {"post"}
