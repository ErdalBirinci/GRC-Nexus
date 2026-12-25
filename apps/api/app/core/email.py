"""Outbound email delivery over SMTP."""

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage as StdlibEmailMessage
from email.utils import formatdate, parseaddr
from typing import Protocol

from app.core.config import Settings, SmtpSecurity


class EmailDeliveryError(Exception):
    """Raised when the SMTP relay permanently rejects a message."""


class TransientEmailDeliveryError(EmailDeliveryError):
    """Raised when a temporary SMTP failure can be retried."""


@dataclass(frozen=True)
class OutboundEmail:
    recipient: str
    subject: str
    text_body: str
    html_body: str
    headers: tuple[tuple[str, str], ...] = ()


class EmailSender(Protocol):
    async def send(self, message: OutboundEmail) -> None: ...

    async def aclose(self) -> None: ...


def build_mime_message(message: OutboundEmail, from_header: str) -> StdlibEmailMessage:
    email = StdlibEmailMessage()
    email["From"] = from_header
    email["To"] = message.recipient
    email["Subject"] = message.subject
    email["Date"] = formatdate(localtime=False)
    for name, value in message.headers:
        email[name] = value
    email.set_content(message.text_body, subtype="plain", charset="utf-8")
    email.add_alternative(message.html_body, subtype="html", charset="utf-8")
    return email


class SmtpEmailSender:
    """Send email through an operator-configured SMTP relay."""

    def __init__(self, settings: Settings) -> None:
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._security = settings.smtp_security
        self._username = settings.smtp_username
        self._password = (
            settings.smtp_password.get_secret_value() if settings.smtp_password else None
        )
        self._timeout = settings.smtp_timeout_seconds
        self._from_header = settings.email_from
        self._from_address = parseaddr(settings.email_from)[1]

    async def send(self, message: OutboundEmail) -> None:
        try:
            await asyncio.to_thread(self._send_sync, message)
        except smtplib.SMTPRecipientsRefused as exc:
            if any(400 <= code < 500 for code, _ in exc.recipients.values()):
                raise TransientEmailDeliveryError("Temporary email delivery failure.") from None
            raise EmailDeliveryError("Permanent email delivery failure.") from None
        except smtplib.SMTPResponseException as exc:
            if 400 <= exc.smtp_code < 500:
                raise TransientEmailDeliveryError("Temporary email delivery failure.") from None
            raise EmailDeliveryError("Permanent email delivery failure.") from None
        except (OSError, smtplib.SMTPServerDisconnected):
            raise TransientEmailDeliveryError("Temporary email delivery failure.") from None
        except smtplib.SMTPException:
            raise EmailDeliveryError("Permanent email delivery failure.") from None

    def _send_sync(self, message: OutboundEmail) -> None:
        context = ssl.create_default_context()
        if self._security is SmtpSecurity.SSL:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                self._host,
                self._port,
                timeout=self._timeout,
                context=context,
            )
        else:
            client = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        try:
            if self._security is SmtpSecurity.STARTTLS:
                client.ehlo()
                client.starttls(context=context)
                client.ehlo()
            if self._username:
                client.login(self._username, self._password or "")
            client.send_message(
                build_mime_message(message, self._from_header),
                from_addr=self._from_address,
                to_addrs=[message.recipient],
            )
        finally:
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                client.close()

    async def aclose(self) -> None:
        return None
