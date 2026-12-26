"""Unit tests for privacy schema validation and deadline computation."""

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from app.modules.privacy.schemas import (
    ConsentLawfulBasis,
    ConsentStatus,
    ControllerRole,
    DpiaCreate,
    DpiaStatus,
    DpiaUpdate,
    DsrCreate,
    DsrUpdate,
    LawfulBasis,
    PrivacyBreachCreate,
    PrivacyConsentCreate,
    PrivacyConsentUpdate,
    PrivacyRiskRating,
    PrivacyTransferCreate,
    ProcessingActivityCreate,
    ProcessingActivityUpdate,
    compute_dsr_due_date,
)


def test_dsr_due_date_uses_thirty_day_default() -> None:
    assert compute_dsr_due_date(date(2026, 12, 10)) == date(2027, 1, 9)
    assert compute_dsr_due_date(date(2026, 2, 1)) == date(2026, 3, 3)
    assert compute_dsr_due_date(date(2026, 12, 10), 45) == date(2027, 1, 24)

    created = DsrCreate(
        request_code=" dsr-2026-900 ",
        request_type="access",
        requester_name="Synthetic Data Subject",
        received_at=date(2026, 12, 10),
        due_days=45,
    )
    assert created.request_code == "DSR-2026-900"
    assert created.due_days == 45
    with pytest.raises(ValidationError):
        DsrCreate(
            request_code="DSR-2026-901",
            request_type="access",
            requester_name="Synthetic Data Subject",
            received_at=date(2026, 12, 10),
            due_days=5,
        )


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


def test_breach_schema_validates_codes_dates_and_notification_flag() -> None:
    discovered = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    breach = PrivacyBreachCreate(
        breach_code=" br-2026-001 ",
        title="Synthetic lost device",
        description="Synthetic incident description.",
        discovered_at=discovered,
        occurred_at=datetime(2026, 12, 19, 18, 0, tzinfo=UTC),
        risk_level=PrivacyRiskRating.HIGH,
        supervisory_notification_required=True,
        notification_due_at=datetime(2026, 12, 23, 9, 0),
        affected_data_categories="Synthetic contact details",
        affected_individuals_estimate=12,
    )
    assert breach.breach_code == "BR-2026-001"

    with pytest.raises(ValidationError, match="Occurred date"):
        PrivacyBreachCreate(
            breach_code="BR-2026-002",
            title="Synthetic incident",
            description="Synthetic incident description.",
            discovered_at=discovered,
            occurred_at=datetime(2026, 12, 21, 9, 0, tzinfo=UTC),
            risk_level=PrivacyRiskRating.MEDIUM,
            affected_data_categories="Synthetic contact details",
        )
    with pytest.raises(ValidationError, match="requires notification"):
        PrivacyBreachCreate(
            breach_code="BR-2026-003",
            title="Synthetic incident",
            description="Synthetic incident description.",
            discovered_at=discovered,
            risk_level=PrivacyRiskRating.MEDIUM,
            supervisory_notified_at=discovered,
            affected_data_categories="Synthetic contact details",
        )


def test_transfer_and_consent_schemas_validate_values() -> None:
    transfer = PrivacyTransferCreate(
        transfer_code=" tr-001 ",
        recipient_name="Synthetic Payroll Cloud",
        recipient_country="US",
        mechanism="scc",
        tia_summary="Synthetic transfer impact assessment.",
    )
    assert transfer.transfer_code == "TR-001"
    with pytest.raises(ValidationError):
        PrivacyTransferCreate(
            transfer_code="TR/1",
            recipient_name="Synthetic Payroll Cloud",
            recipient_country="US",
            mechanism="scc",
        )

    consent = PrivacyConsentCreate(
        consent_code=" con-001 ",
        subject_reference="subject-pseudonym-001",
        purpose="Synthetic analytics consent.",
        lawful_basis=ConsentLawfulBasis.CONSENT,
        status=ConsentStatus.WITHDRAWN,
        granted_at=date(2026, 1, 1),
        withdrawn_at=date(2026, 2, 1),
    )
    assert consent.consent_code == "CON-001"
    with pytest.raises(ValidationError, match="withdrawal date"):
        PrivacyConsentCreate(
            consent_code="CON-002",
            subject_reference="subject-pseudonym-002",
            purpose="Synthetic analytics consent.",
            lawful_basis=ConsentLawfulBasis.CONSENT,
            status=ConsentStatus.WITHDRAWN,
            granted_at=date(2026, 1, 1),
        )
    with pytest.raises(ValidationError, match="Expiry date"):
        PrivacyConsentCreate(
            consent_code="CON-003",
            subject_reference="subject-pseudonym-003",
            purpose="Synthetic analytics consent.",
            lawful_basis=ConsentLawfulBasis.LEGITIMATE_INTERESTS,
            granted_at=date(2026, 1, 1),
            expires_at=date(2025, 12, 1),
        )
    with pytest.raises(ValidationError):
        PrivacyConsentUpdate()
