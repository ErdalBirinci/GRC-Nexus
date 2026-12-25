from __future__ import annotations

import smtplib
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.core.config import AppEnvironment, AuthMode, Settings, SmtpSecurity
from app.core.email import (
    EmailDeliveryError,
    OutboundEmail,
    SmtpEmailSender,
    TransientEmailDeliveryError,
    build_mime_message,
)
from app.modules.identity.invitation_email import (
    build_invitation_email,
    build_invitation_link,
)


def test_invitation_link_uses_public_url_and_fragment() -> None:
    link = build_invitation_link("https://grc.example.test/", "abc_DEF-123")

    assert link == "https://grc.example.test/invitations/accept#token=abc_DEF-123"
    assert (
        "abc_DEF-123"
        not in build_invitation_link("https://grc.example.test", "abc_DEF-123").split("#", 1)[0]
    )


def test_invitation_email_escapes_html_and_keeps_single_line_subject() -> None:
    message = build_invitation_email(
        recipient="new.person@example.test",
        organization_name="<Acme & Co>\r\nBcc: attacker@example.test",
        role_name="Auditor\nOwner",
        inviter_name="Avery\r\nAdmin",
        token="synthetic-token-123",
        expires_at=datetime(2026, 12, 31, 9, 30, tzinfo=UTC),
        app_public_url="https://grc.example.test",
        organization_id=UUID("11111111-1111-4111-8111-111111111111"),
        invitation_id=UUID("22222222-2222-4222-8222-222222222222"),
    )

    link = "https://grc.example.test/invitations/accept#token=synthetic-token-123"
    assert message.recipient == "new.person@example.test"
    assert "\n" not in message.subject
    assert "\r" not in message.subject
    assert "Bcc:" in message.subject
    assert "<Acme & Co>" in message.text_body
    assert link in message.text_body
    assert link in message.html_body
    assert "&lt;Acme &amp; Co&gt;" in message.html_body
    assert "Avery Admin" in message.text_body
    assert "2026-12-31 09:30 UTC" in message.text_body
    assert message.headers == (
        ("X-GRC-Organization-ID", "11111111-1111-4111-8111-111111111111"),
        ("X-GRC-Invitation-ID", "22222222-2222-4222-8222-222222222222"),
    )


def test_mime_message_has_plain_and_html_alternatives() -> None:
    message = build_mime_message(
        OutboundEmail(
            recipient="new.person@example.test",
            subject="Invitation",
            text_body="Plain body",
            html_body="<p>HTML body</p>",
            headers=(("X-GRC-Invitation-ID", "22222222-2222-4222-8222-222222222222"),),
        ),
        "GRC Nexus <no-reply@grc-nexus.test>",
    )

    assert message["From"] == "GRC Nexus <no-reply@grc-nexus.test>"
    assert message["To"] == "new.person@example.test"
    assert message["Subject"] == "Invitation"
    assert message["X-GRC-Invitation-ID"] == "22222222-2222-4222-8222-222222222222"
    assert message.is_multipart()
    plain = message.get_body(preferencelist=("plain",))
    html = message.get_body(preferencelist=("html",))
    assert plain is not None and "Plain body" in plain.get_content()
    assert html is not None and "HTML body" in html.get_content()


@pytest.mark.asyncio
async def test_smtp_sender_uses_starttls_and_authentication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instances: list[FakeSmtp] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            self.host = host
            self.port = port
            self.timeout = timeout
            self.ehlo_calls = 0
            self.starttls_calls = 0
            self.login_args: tuple[str, str] | None = None
            self.sent: tuple[object, str, list[str]] | None = None
            self.quit_called = False
            instances.append(self)

        def ehlo(self) -> None:
            self.ehlo_calls += 1

        def starttls(self, *, context: object) -> None:
            assert context is not None
            self.starttls_calls += 1

        def login(self, username: str, password: str) -> None:
            self.login_args = (username, password)

        def send_message(self, message: object, from_addr: str, to_addrs: list[str]) -> None:
            self.sent = (message, from_addr, to_addrs)

        def quit(self) -> None:
            self.quit_called = True

        def close(self) -> None:
            return None

    monkeypatch.setattr("app.core.email.smtplib.SMTP", FakeSmtp)
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url="postgresql+asyncpg://grc_nexus:pw@db.test:5432/grc_nexus",
        smtp_host="smtp.example.test",
        smtp_port=2525,
        smtp_security=SmtpSecurity.STARTTLS,
        smtp_username="mailer",
        smtp_password="synthetic-password",
        email_from="GRC Nexus <no-reply@grc-nexus.test>",
    )
    sender = SmtpEmailSender(settings)

    await sender.send(
        OutboundEmail(
            recipient="new.person@example.test",
            subject="Invitation",
            text_body="Plain body",
            html_body="<p>HTML body</p>",
        )
    )

    assert len(instances) == 1
    client = instances[0]
    assert client.host == "smtp.example.test"
    assert client.port == 2525
    assert client.ehlo_calls == 2
    assert client.starttls_calls == 1
    assert client.login_args == ("mailer", "synthetic-password")
    assert client.sent is not None
    assert client.sent[1] == "no-reply@grc-nexus.test"
    assert client.sent[2] == ["new.person@example.test"]
    assert client.quit_called is True


@pytest.mark.asyncio
async def test_smtp_sender_marks_connection_failures_as_transient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            raise OSError("connection refused")

    monkeypatch.setattr("app.core.email.smtplib.SMTP", FailingSmtp)
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url="postgresql+asyncpg://grc_nexus:pw@db.test:5432/grc_nexus",
    )
    sender = SmtpEmailSender(settings)

    with pytest.raises(TransientEmailDeliveryError):
        await sender.send(
            OutboundEmail(
                recipient="new.person@example.test",
                subject="Invitation",
                text_body="Plain body",
                html_body="<p>HTML body</p>",
            )
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("smtp_code", "expected_error"),
    ((451, TransientEmailDeliveryError), (550, EmailDeliveryError)),
)
async def test_smtp_sender_classifies_smtp_response_codes(
    monkeypatch: pytest.MonkeyPatch,
    smtp_code: int,
    expected_error: type[EmailDeliveryError],
) -> None:
    class RejectingSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            self.closed = False

        def ehlo(self) -> None:
            return None

        def send_message(self, message: object, from_addr: str, to_addrs: list[str]) -> None:
            raise smtplib.SMTPDataError(smtp_code, b"synthetic rejection")

        def quit(self) -> None:
            self.closed = True

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr("app.core.email.smtplib.SMTP", RejectingSmtp)
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url="postgresql+asyncpg://grc_nexus:pw@db.test:5432/grc_nexus",
    )
    sender = SmtpEmailSender(settings)

    with pytest.raises(expected_error) as exc_info:
        await sender.send(
            OutboundEmail(
                recipient="new.person@example.test",
                subject="Invitation",
                text_body="Plain body",
                html_body="<p>HTML body</p>",
            )
        )
    assert isinstance(exc_info.value, TransientEmailDeliveryError) is (smtp_code < 500)
