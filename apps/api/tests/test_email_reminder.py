from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.api.v1.health import compute_metric_alerts
from app.core.config import Settings
from app.modules.identity.invitation_email import build_invitation_reminder_email


def test_reminder_email_has_separate_subject_and_safe_headers() -> None:
    message = build_invitation_reminder_email(
        recipient="new.person@example.test",
        organization_name="Synthetic Acme",
        role_name="Auditor",
        inviter_name="Avery Admin",
        token="synthetic-reminder-token",
        expires_at=datetime(2026, 12, 31, 9, 30, tzinfo=UTC),
        app_public_url="https://grc.example.test",
        organization_id=UUID("11111111-1111-4111-8111-111111111111"),
        invitation_id=UUID("22222222-2222-4222-8222-222222222222"),
    )

    assert message.subject.startswith("Reminder:")
    assert "The previous link is no longer valid." in message.text_body
    assert "https://grc.example.test/invitations/accept#token=synthetic-reminder-token" in (
        message.text_body
    )
    assert message.headers == (
        ("X-GRC-Organization-ID", "11111111-1111-4111-8111-111111111111"),
        ("X-GRC-Invitation-ID", "22222222-2222-4222-8222-222222222222"),
    )


def test_metric_alerts_use_thresholds_and_minimum_sample() -> None:
    settings = Settings(
        _env_file=None,
        ops_alert_bounce_rate=0.2,
        ops_alert_min_samples=5,
        ops_alert_failed_threshold=3,
    )
    low_sample = {
        "invitation_email": {
            "send_total": 2,
            "sent_total": 2,
            "resend_total": 0,
            "cancelled_total": 0,
            "failed_total": 1,
            "retry_total": 0,
            "bounced_total": 2,
        }
    }
    assert compute_metric_alerts(low_sample, settings) == []
    high = {
        "invitation_email": {
            "send_total": 10,
            "sent_total": 10,
            "resend_total": 0,
            "cancelled_total": 0,
            "failed_total": 3,
            "retry_total": 0,
            "bounced_total": 3,
        }
    }
    assert compute_metric_alerts(high, settings) == [
        "high_bounce_rate",
        "repeated_delivery_failures",
    ]


def test_new_email_settings_are_validated() -> None:
    settings = Settings(
        _env_file=None,
        bounce_inbox_host="imap.example.test",
        bounce_inbox_username="bounce-reader",
        bounce_inbox_password="synthetic-inbox-password",
        bounce_webhook_signing_secret="x" * 32,
        invitation_reminder_lead_seconds=3600,
        email_data_retention_days=30,
    )
    assert settings.bounce_inbox_mailbox == "INBOX"
    assert settings.invitation_reminders_enabled is True
    assert "synthetic-inbox-password" not in repr(settings)
    assert "x" * 32 not in repr(settings)
