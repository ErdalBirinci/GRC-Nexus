"""Unit tests for durable job validation and retry timing."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.modules.jobs.service import (
    JOB_RETRY_MAX_SECONDS,
    _validate_payload,
    ensure_utc,
    retry_delay_seconds,
)


def test_retry_delay_uses_capped_exponential_backoff() -> None:
    assert retry_delay_seconds(1) == 30
    assert retry_delay_seconds(2) == 60
    assert retry_delay_seconds(3) == 120
    assert retry_delay_seconds(100) == JOB_RETRY_MAX_SECONDS


def test_ensure_utc_normalizes_naive_and_aware_values() -> None:
    naive = datetime(2026, 12, 26, 10, 0)
    assert ensure_utc(naive).tzinfo is UTC
    assert ensure_utc(naive).hour == 10
    offset = datetime(2026, 12, 26, 12, 0, tzinfo=UTC).astimezone(timezone(timedelta(hours=2)))
    assert ensure_utc(offset) == datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


def test_job_payload_rejects_secrets_and_nested_values() -> None:
    assert _validate_payload({"integration_id": "abc", "attempt": 1, "flag": True}) == {
        "integration_id": "abc",
        "attempt": 1,
        "flag": True,
    }
    with pytest.raises(ValueError, match="credential"):
        _validate_payload({"access_token": "not-allowed"})
    with pytest.raises(ValueError, match="credential"):
        _validate_payload({"api_key": "not-allowed"})
    with pytest.raises(ValueError, match="scalar"):
        _validate_payload({"nested": {"value": 1}})
    with pytest.raises(ValueError, match="too long"):
        _validate_payload({"note": "x" * 501})
    with pytest.raises(ValueError, match="too many"):
        _validate_payload({f"field_{index}": index for index in range(21)})
    with pytest.raises(ValueError, match="finite"):
        _validate_payload({"number": float("nan")})
    with pytest.raises(ValueError, match="range"):
        _validate_payload({"number": 2**63})
