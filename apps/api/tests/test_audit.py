import pytest

from app.core.audit import validate_audit_metadata


def test_audit_metadata_accepts_allowlisted_simple_values() -> None:
    metadata = validate_audit_metadata(
        {"fields": ["name"], "from": "active", "to": "suspended", "count": 1}
    )

    assert metadata == {"fields": ["name"], "from": "active", "to": "suspended", "count": 1}


@pytest.mark.parametrize(
    "metadata",
    [
        {"BadKey": "value"},
        {"value": {"nested": "object"}},
        {"value": "x" * 501},
        {"items": [f"item-{index}" for index in range(51)]},
        {"items": [1, 2]},
    ],
)
def test_audit_metadata_rejects_unsafe_values(metadata: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        validate_audit_metadata(metadata)
