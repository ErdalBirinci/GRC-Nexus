"""Unit tests for asset register and risk acceptance schemas."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.modules.assets.schemas import (
    AssetCreate,
    AssetCriticality,
    AssetType,
    AssetUpdate,
)
from app.modules.risks.schemas import (
    RiskAcceptanceCreate,
    RiskAcceptanceDecision,
    RiskAcceptanceDecisionRequest,
    RiskUpdate,
)


def test_asset_create_normalizes_code_and_defaults() -> None:
    payload = AssetCreate(asset_code=" acme-pay-01 ", name=" Payment gateway ")

    assert payload.asset_code == "ACME-PAY-01"
    assert payload.name == "Payment gateway"
    assert payload.asset_type is AssetType.OTHER
    assert payload.criticality is AssetCriticality.MEDIUM


@pytest.mark.parametrize("code", ["", "a", "bad code!", "x" * 65])
def test_asset_create_rejects_invalid_codes(code: str) -> None:
    with pytest.raises(ValidationError):
        AssetCreate(asset_code=code, name="Synthetic asset")


def test_asset_create_rejects_blank_name_and_invalid_type() -> None:
    with pytest.raises(ValidationError):
        AssetCreate(asset_code="ACME-ASSET-01", name="   ")
    with pytest.raises(ValidationError):
        AssetCreate(asset_code="ACME-ASSET-01", name="Asset", asset_type="mainframe")


def test_asset_update_requires_non_null_core_fields() -> None:
    with pytest.raises(ValidationError):
        AssetUpdate()
    with pytest.raises(ValidationError):
        AssetUpdate(name=None)
    with pytest.raises(ValidationError):
        AssetUpdate(status=None)

    clearing_owner = AssetUpdate(owner_membership_id=None, description="   ")
    assert clearing_owner.owner_membership_id is None
    assert clearing_owner.description is None


def test_risk_update_can_clear_asset_link() -> None:
    payload = RiskUpdate(asset_id=None)

    assert "asset_id" in payload.model_fields_set
    assert payload.asset_id is None


def test_risk_acceptance_schemas_validate_input() -> None:
    with pytest.raises(ValidationError):
        RiskAcceptanceCreate(justification="   ", expires_at=date(2027, 12, 31))

    create = RiskAcceptanceCreate(
        justification=" Accept residual risk until migration completes. ",
        expires_at=date(2027, 12, 31),
    )
    assert create.justification == "Accept residual risk until migration completes."

    decision = RiskAcceptanceDecisionRequest(
        decision=RiskAcceptanceDecision.APPROVED,
        decision_note="  ",
    )
    assert decision.decision is RiskAcceptanceDecision.APPROVED
    assert decision.decision_note is None

    with pytest.raises(ValidationError):
        RiskAcceptanceDecisionRequest(decision="pending")  # type: ignore[arg-type]
