"""Unit tests for delivery status notification parsing."""

from __future__ import annotations

from uuid import UUID

from app.modules.identity.bounce_dsn import parse_dsn_bounce
from app.modules.identity.schemas import EmailBounceType

ORG_ID = "11111111-1111-4111-8111-111111111111"
INVITATION_ID = "22222222-2222-4222-8222-222222222222"


def make_dsn(
    *,
    status: str = "5.1.1",
    action: str = "failed",
    diagnostic: str = "smtp; 550 5.1.1 User unknown",
    original_headers: bool = True,
    message_id: str = "<original-message@example.test>",
    organization_id: str = ORG_ID,
    invitation_id: str = INVITATION_ID,
    recipient: str = "bounce.person@example.test",
) -> bytes:
    original = (
        "From: GRC Nexus <no-reply@grc-nexus.test>\r\n"
        f"To: {recipient}\r\n"
        "Subject: You are invited\r\n"
        f"Message-ID: {message_id}\r\n"
        f"X-GRC-Organization-ID: {organization_id}\r\n"
        f"X-GRC-Invitation-ID: {invitation_id}\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "Invitation body.\r\n"
        if original_headers
        else "From: no-reply@grc-nexus.test\r\n\r\nNo correlation headers.\r\n"
    )
    return (
        "From: Mail Delivery System <mailer-daemon@mx.example.test>\r\n"
        "To: bounce-inbox@example.test\r\n"
        "Subject: Delivery Status Notification (Failure)\r\n"
        "Message-ID: <dsn-report@mx.example.test>\r\n"
        "MIME-Version: 1.0\r\n"
        'Content-Type: multipart/report; report-type=delivery-status; boundary="DsnBoundary"\r\n'
        "\r\n"
        "--DsnBoundary\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "Delivery failed.\r\n"
        "--DsnBoundary\r\n"
        "Content-Type: message/delivery-status\r\n"
        "\r\n"
        "Reporting-MTA: dns; mx.example.test\r\n"
        "\r\n"
        "Final-Recipient: rfc822; bounce.person@example.test\r\n"
        f"Action: {action}\r\n"
        f"Status: {status}\r\n"
        f"Diagnostic-Code: {diagnostic}\r\n"
        "\r\n"
        "--DsnBoundary\r\n"
        "Content-Type: message/rfc822\r\n"
        "\r\n"
        f"{original}"
        "--DsnBoundary--\r\n"
    ).encode()


def test_parse_hard_dsn_maps_correlation_headers_to_bounce_payload() -> None:
    payload = parse_dsn_bounce(make_dsn())

    assert payload is not None
    assert payload.organization_id == UUID(ORG_ID)
    assert payload.invitation_id == UUID(INVITATION_ID)
    assert payload.recipient == "bounce.person@example.test"
    assert payload.bounce_type is EmailBounceType.HARD
    assert payload.reason_code == "mailbox_unavailable"
    assert payload.event_id == "<original-message@example.test>"
    assert "550" not in (payload.reason_code or "")


def test_parse_soft_dsn_uses_temporary_status() -> None:
    payload = parse_dsn_bounce(make_dsn(status="4.2.2", diagnostic="smtp; 452 Mailbox full"))

    assert payload is not None
    assert payload.bounce_type is EmailBounceType.SOFT
    assert payload.reason_code == "mailbox_full"


def test_parse_ignores_delivered_and_uncorrelated_reports() -> None:
    assert parse_dsn_bounce(make_dsn(status="2.0.0", action="delivered")) is None
    assert parse_dsn_bounce(make_dsn(original_headers=False)) is None
    assert parse_dsn_bounce(b"Subject: ordinary mail\r\n\r\nHello\r\n") is None


def test_parse_falls_back_to_hashed_event_id_without_message_id() -> None:
    raw = (
        make_dsn()
        .replace(b"Message-ID: <original-message@example.test>\r\n", b"")
        .replace(b"Message-ID: <dsn-report@mx.example.test>\r\n", b"")
    )

    first = parse_dsn_bounce(raw)
    second = parse_dsn_bounce(raw)

    assert first is not None and second is not None
    assert first.event_id is not None and first.event_id.startswith("dsn:")
    assert first.event_id == second.event_id
