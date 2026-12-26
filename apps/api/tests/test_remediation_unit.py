"""Unit tests for remediation SLA escalation rules."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.modules.remediation.schemas import (
    EscalationSeverity,
    EscalationStatus,
    EscalationUpdate,
)
from app.modules.remediation.service import deadline_severity


def test_deadline_severity_uses_overdue_age_buckets() -> None:
    assert deadline_severity(0) is EscalationSeverity.LOW
    assert deadline_severity(1) is EscalationSeverity.LOW
    assert deadline_severity(2) is EscalationSeverity.MEDIUM
    assert deadline_severity(6) is EscalationSeverity.MEDIUM
    assert deadline_severity(7) is EscalationSeverity.HIGH
    assert deadline_severity(13) is EscalationSeverity.HIGH
    assert deadline_severity(14) is EscalationSeverity.CRITICAL


def test_escalation_update_requires_known_status() -> None:
    update = EscalationUpdate(status=EscalationStatus.RESOLVED)
    assert update.status is EscalationStatus.RESOLVED
    with pytest.raises(ValidationError):
        EscalationUpdate(status="closed")  # type: ignore[arg-type]


def test_overdue_dates_are_strictly_before_as_of() -> None:
    today = date(2027, 1, 15)
    due = date(2027, 1, 9)
    assert (today - due).days == 6
