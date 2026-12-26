"""Unit tests for governance register schemas."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.modules.governance.schemas import (
    AiLifecycleStatus,
    AiRiskClassification,
    AiScreeningOutcome,
    AiSystemCreate,
    AiSystemUpdate,
    RegulatoryImpactLevel,
    RegulatoryUpdateCreate,
    RegulatoryUpdateStatus,
    RegulatoryUpdateUpdate,
)


def test_ai_system_create_normalizes_and_validates() -> None:
    payload = AiSystemCreate(
        system_code=" ai-cv-001 ",
        name="  Synthetic CV screening  ",
        purpose="Synthetic screening purpose.",
        provider="Synthetic provider",
        lifecycle_status=AiLifecycleStatus.PRODUCTION,
        risk_classification=AiRiskClassification.HIGH,
        screening_outcome=AiScreeningOutcome.REQUIRED,
        human_oversight="Synthetic human review before decisions.",
        data_categories="Synthetic applicant data",
    )
    assert payload.system_code == "AI-CV-001"
    assert payload.name == "Synthetic CV screening"
    with pytest.raises(ValidationError):
        AiSystemCreate(
            system_code="bad code!",
            name="Synthetic",
            purpose="Synthetic purpose.",
            provider="Synthetic provider",
            human_oversight="Synthetic oversight.",
            data_categories="Synthetic data",
        )
    with pytest.raises(ValidationError):
        AiSystemCreate(
            system_code="AI-002",
            name="   ",
            purpose="Synthetic purpose.",
            provider="Synthetic provider",
            human_oversight="Synthetic oversight.",
            data_categories="Synthetic data",
        )


def test_ai_system_update_requires_fields_and_non_null_required_values() -> None:
    with pytest.raises(ValidationError):
        AiSystemUpdate()
    with pytest.raises(ValidationError):
        AiSystemUpdate(name=None)
    with pytest.raises(ValidationError):
        AiSystemUpdate(risk_classification=None)
    update = AiSystemUpdate(description="  Synthetic updated  ")
    assert update.description == "Synthetic updated"


def test_regulatory_update_create_and_update_validation() -> None:
    payload = RegulatoryUpdateCreate(
        reference_code=" eu-ai-act-2026 ",
        title="  Synthetic regulatory update  ",
        regulator="Synthetic regulator",
        jurisdiction="EU",
        summary="Synthetic summary.",
        impact_level=RegulatoryImpactLevel.HIGH,
        status=RegulatoryUpdateStatus.NEW,
        published_at=date(2026, 1, 1),
        effective_at=date(2026, 8, 2),
    )
    assert payload.reference_code == "EU-AI-ACT-2026"
    assert payload.title == "Synthetic regulatory update"
    with pytest.raises(ValidationError, match="Effective date"):
        RegulatoryUpdateCreate(
            reference_code="EU-2027",
            title="Synthetic update",
            regulator="Synthetic regulator",
            jurisdiction="EU",
            summary="Synthetic summary.",
            published_at=date(2026, 8, 2),
            effective_at=date(2026, 1, 1),
        )
    with pytest.raises(ValidationError):
        RegulatoryUpdateUpdate()
    with pytest.raises(ValidationError):
        RegulatoryUpdateUpdate(status=None)
    assert RegulatoryUpdateUpdate(status=RegulatoryUpdateStatus.ASSESSING).status is (
        RegulatoryUpdateStatus.ASSESSING
    )
