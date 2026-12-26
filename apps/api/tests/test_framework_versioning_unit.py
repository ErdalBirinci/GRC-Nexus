"""Unit tests for framework versioning and cross-framework mapping schemas."""

import uuid
from datetime import date

import pytest
from pydantic import ValidationError

from app.modules.isms.schemas import (
    CrossFrameworkMappingCreate,
    CrossFrameworkMappingReview,
    CrossFrameworkRelationship,
    FrameworkVersionCreate,
    FrameworkVersionStatus,
    FrameworkVersionUpdate,
    MappingApprovalStatus,
)


def test_framework_version_create_normalizes_and_validates_dates() -> None:
    payload = FrameworkVersionCreate(
        framework_id=uuid.uuid4(),
        version_label="  2026.2  ",
        status=FrameworkVersionStatus.ACTIVE,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
    )
    assert payload.version_label == "2026.2"
    with pytest.raises(ValidationError, match="Effective end date"):
        FrameworkVersionCreate(
            framework_id=uuid.uuid4(),
            version_label="2026.2",
            effective_from=date(2026, 12, 31),
            effective_to=date(2026, 1, 1),
        )
    with pytest.raises(ValidationError):
        FrameworkVersionCreate(framework_id=uuid.uuid4(), version_label="   ")


def test_framework_version_update_requires_fields_and_non_null_required_values() -> None:
    with pytest.raises(ValidationError):
        FrameworkVersionUpdate()
    with pytest.raises(ValidationError):
        FrameworkVersionUpdate(version_label=None)
    with pytest.raises(ValidationError):
        FrameworkVersionUpdate(status=None)
    update = FrameworkVersionUpdate(change_summary="  Synthetic update  ")
    assert update.change_summary == "Synthetic update"
    assert update.model_fields_set == {"change_summary"}


def test_cross_framework_mapping_create_and_review_validation() -> None:
    requirement_id = uuid.uuid4()
    other_id = uuid.uuid4()
    payload = CrossFrameworkMappingCreate(
        source_requirement_id=requirement_id,
        target_requirement_id=other_id,
        relationship=CrossFrameworkRelationship.EQUIVALENT,
        rationale="  Synthetic rationale.  ",
    )
    assert payload.rationale == "Synthetic rationale."
    with pytest.raises(ValidationError, match="itself"):
        CrossFrameworkMappingCreate(
            source_requirement_id=requirement_id,
            target_requirement_id=requirement_id,
            relationship=CrossFrameworkRelationship.RELATED,
            rationale="Synthetic rationale.",
        )
    with pytest.raises(ValidationError):
        CrossFrameworkMappingReview(status=MappingApprovalStatus.PENDING)
    with pytest.raises(ValidationError, match="review note"):
        CrossFrameworkMappingReview(status=MappingApprovalStatus.REJECTED)
    approved = CrossFrameworkMappingReview(
        status=MappingApprovalStatus.APPROVED, review_note="  Synthetic approval.  "
    )
    assert approved.review_note == "Synthetic approval."
