from datetime import date

import pytest
from pydantic import ValidationError

from app.modules.vendors.schemas import (
    AssessmentRiskRating,
    AssessmentStatus,
    VendorAssessmentCreate,
    VendorCreate,
    VendorCriticality,
    VendorStatus,
    VendorUpdate,
)


def test_vendor_create_normalizes_code_name_and_contact_fields() -> None:
    payload = VendorCreate(
        vendor_code=" acme-cloud-01 ",
        name="  Acme Cloud Hosting  ",
        category="cloud",
        criticality="high",
        contact_name="  Security Desk  ",
        contact_email=" Security@Vendor.TEST ",
        contact_phone="  +1 555 0100  ",
        description="  Synthetic hosting provider.  ",
        next_review_at=date(2027, 6, 30),
    )

    assert payload.vendor_code == "ACME-CLOUD-01"
    assert payload.name == "Acme Cloud Hosting"
    assert payload.criticality is VendorCriticality.HIGH
    assert payload.status is VendorStatus.ACTIVE
    assert payload.contact_name == "Security Desk"
    assert payload.contact_email == "security@vendor.test"
    assert payload.contact_phone == "+1 555 0100"
    assert payload.description == "Synthetic hosting provider."


@pytest.mark.parametrize(
    "overrides",
    [
        {"vendor_code": "x"},
        {"vendor_code": "bad code!"},
        {"name": "   "},
        {"contact_email": "not-an-email"},
        {"contact_email": "a@b"},
        {"criticality": "extreme"},
        {"status": "unknown"},
        {"category": "hardware"},
    ],
)
def test_vendor_create_rejects_invalid_values(overrides: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "vendor_code": "VENDOR-01",
        "name": "Synthetic Vendor",
    }
    payload.update(overrides)

    with pytest.raises(ValidationError):
        VendorCreate.model_validate(payload)


def test_vendor_update_requires_a_change_and_required_non_null_fields() -> None:
    with pytest.raises(ValidationError, match="at least one field"):
        VendorUpdate()
    with pytest.raises(ValidationError, match="must not be null"):
        VendorUpdate(name=None)
    with pytest.raises(ValidationError):
        VendorUpdate(contact_email="invalid")

    cleared = VendorUpdate(next_review_at=None, owner_membership_id=None)
    assert cleared.model_fields_set == {"next_review_at", "owner_membership_id"}
    changed = VendorUpdate(vendor_code=" acme-002 ", status="under_review")
    assert changed.vendor_code == "ACME-002"
    assert changed.status is VendorStatus.UNDER_REVIEW


def test_vendor_assessment_validation_defaults_and_date_order() -> None:
    assessment = VendorAssessmentCreate(
        assessment_date=date(2027, 1, 15),
        risk_rating=AssessmentRiskRating.HIGH,
        summary="  Synthetic assessment summary.  ",
        next_review_at=date(2027, 7, 15),
    )

    assert assessment.summary == "Synthetic assessment summary."
    assert assessment.status is AssessmentStatus.COMPLETED
    assert assessment.assessed_by_membership_id is None

    with pytest.raises(ValidationError, match="Next review date"):
        VendorAssessmentCreate(
            assessment_date=date(2027, 1, 15),
            risk_rating=AssessmentRiskRating.HIGH,
            summary="Synthetic assessment summary.",
            next_review_at=date(2027, 1, 14),
        )
    with pytest.raises(ValidationError):
        VendorAssessmentCreate(
            assessment_date=date(2027, 1, 15),
            risk_rating="extreme",
            summary="Synthetic assessment summary.",
        )
