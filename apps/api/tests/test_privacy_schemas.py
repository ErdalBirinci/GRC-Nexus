"""Unit tests for privacy schema validation and deadline computation."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.modules.privacy.schemas import (
    ControllerRole,
    DpiaCreate,
    DpiaStatus,
    DpiaUpdate,
    DsrUpdate,
    LawfulBasis,
    PrivacyRiskRating,
    ProcessingActivityCreate,
    ProcessingActivityUpdate,
    compute_dsr_due_date,
)


def test_dsr_due_date_uses_thirty_day_default() -> None:
    assert compute_dsr_due_date(date(2026, 12, 10)) == date(2027, 1, 9)
    assert compute_dsr_due_date(date(2026, 2, 1)) == date(2026, 3, 3)


def test_processing_activity_create_normalizes_and_validates() -> None:
    payload = ProcessingActivityCreate(
        activity_code=" hr-proc-002 ",
        name="Synthetic payroll",
        purpose="Synthetic payroll administration.",
        lawful_basis=LawfulBasis.CONTRACT,
        controller_role=ControllerRole.CONTROLLER,
        data_subject_categories="Synthetic employees",
        personal_data_categories="Payroll data",
        retention_period="7 years",
    )
    assert payload.activity_code == "HR-PROC-002"

    with pytest.raises(ValidationError):
        ProcessingActivityCreate(
            activity_code="X1",
            name="   ",
            purpose="Synthetic payroll.",
            lawful_basis=LawfulBasis.CONTRACT,
            data_subject_categories="Synthetic employees",
            personal_data_categories="Payroll data",
            retention_period="7 years",
        )

    with pytest.raises(ValidationError, match="Next review date"):
        ProcessingActivityCreate(
            activity_code="HR-PROC-003",
            name="Synthetic payroll",
            purpose="Synthetic payroll administration.",
            lawful_basis=LawfulBasis.CONTRACT,
            data_subject_categories="Synthetic employees",
            personal_data_categories="Payroll data",
            retention_period="7 years",
            last_reviewed_at=date(2026, 12, 10),
            next_review_at=date(2026, 12, 1),
        )


def test_update_schemas_reject_empty_and_null_required_fields() -> None:
    with pytest.raises(ValidationError):
        ProcessingActivityUpdate()
    with pytest.raises(ValidationError):
        ProcessingActivityUpdate(name=None)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        DpiaUpdate()
    with pytest.raises(ValidationError):
        DsrUpdate()

    updated = DsrUpdate(status="in_progress", resolution_summary="   ")
    assert updated.resolution_summary is None


def test_dpia_schema_allows_approved_status_with_dpo_opinion() -> None:
    common = {
        "processing_activity_id": "00000000-0000-0000-0000-000000000001",
        "title": "Synthetic DPIA",
        "screening_outcome": "required",
        "risk_rating": PrivacyRiskRating.HIGH,
        "necessity_assessment": "Synthetic necessity assessment.",
        "risk_description": "Synthetic risk description.",
    }
    approved = DpiaCreate(**common, status=DpiaStatus.APPROVED, dpo_opinion="Synthetic advice.")
    assert approved.status == DpiaStatus.APPROVED
    assert approved.dpo_opinion == "Synthetic advice."
