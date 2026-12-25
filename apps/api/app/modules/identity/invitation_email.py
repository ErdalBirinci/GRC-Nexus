"""Compose invitation emails for the persistent email delivery queue."""

import html
import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from app.core.email import OutboundEmail


def _single_line(value: str, *, fallback: str, limit: int = 200) -> str:
    printable = "".join(character if character.isprintable() else " " for character in value)
    cleaned = " ".join(printable.split())
    return cleaned[:limit] or fallback


def build_invitation_link(app_public_url: str, token: str) -> str:
    return f"{app_public_url.rstrip('/')}/invitations/accept#token={quote(token, safe='')}"


def build_invitation_email(
    *,
    recipient: str,
    organization_name: str,
    role_name: str,
    inviter_name: str,
    token: str,
    expires_at: datetime,
    app_public_url: str,
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
) -> OutboundEmail:
    organization = _single_line(organization_name, fallback="your organization")
    role = _single_line(role_name, fallback="member")
    inviter = _single_line(inviter_name, fallback="An administrator")
    link = build_invitation_link(app_public_url, token)
    expires = expires_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    subject = _single_line(
        f"You are invited to join {organization} on GRC Nexus",
        fallback="You are invited to GRC Nexus",
        limit=300,
    )
    text_body = (
        "Hello,\n\n"
        f"{inviter} invited you to join {organization} as {role} on GRC Nexus.\n\n"
        "Open this link to accept the invitation:\n"
        f"{link}\n\n"
        f"This single-use link expires on {expires}.\n\n"
        "If you were not expecting this invitation, you can ignore this email.\n"
    )
    escaped_org = html.escape(organization)
    escaped_role = html.escape(role)
    escaped_inviter = html.escape(inviter)
    escaped_link = html.escape(link, quote=True)
    html_body = (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<body>\n"
        "<p>Hello,</p>\n"
        f"<p>{escaped_inviter} invited you to join <strong>{escaped_org}</strong> "
        f"as <strong>{escaped_role}</strong> on GRC Nexus.</p>\n"
        f'<p><a href="{escaped_link}">Accept invitation</a></p>\n'
        f"<p>This single-use link expires on {html.escape(expires)}.</p>\n"
        "<p>If you were not expecting this invitation, you can ignore this email.</p>\n"
        "</body>\n"
        "</html>\n"
    )
    return OutboundEmail(
        recipient=recipient,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        headers=(
            ("X-GRC-Organization-ID", str(organization_id)),
            ("X-GRC-Invitation-ID", str(invitation_id)),
        ),
    )


def build_invitation_reminder_email(
    *,
    recipient: str,
    organization_name: str,
    role_name: str,
    inviter_name: str,
    token: str,
    expires_at: datetime,
    app_public_url: str,
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
) -> OutboundEmail:
    organization = _single_line(organization_name, fallback="your organization")
    role = _single_line(role_name, fallback="member")
    inviter = _single_line(inviter_name, fallback="An administrator")
    link = build_invitation_link(app_public_url, token)
    expires = expires_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    subject = _single_line(
        f"Reminder: join {organization} on GRC Nexus",
        fallback="Reminder: accept your GRC Nexus invitation",
        limit=300,
    )
    text_body = (
        "Hello,\n\n"
        f"This is a reminder that {inviter} invited you to join {organization} as {role} "
        "on GRC Nexus.\n\n"
        "Open this link to accept the invitation:\n"
        f"{link}\n\n"
        f"This single-use link still expires on {expires}.\n\n"
        "The previous link is no longer valid. If you were not expecting this invitation, "
        "you can ignore this email.\n"
    )
    escaped_org = html.escape(organization)
    escaped_role = html.escape(role)
    escaped_inviter = html.escape(inviter)
    escaped_link = html.escape(link, quote=True)
    html_body = (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<body>\n"
        "<p>Hello,</p>\n"
        f"<p>This is a reminder that {escaped_inviter} invited you to join "
        f"<strong>{escaped_org}</strong> as <strong>{escaped_role}</strong> on GRC Nexus.</p>\n"
        f'<p><a href="{escaped_link}">Accept invitation</a></p>\n'
        f"<p>This single-use link still expires on {html.escape(expires)}.</p>\n"
        "<p>The previous link is no longer valid. If you were not expecting this "
        "invitation, you can ignore this email.</p>\n"
        "</body>\n"
        "</html>\n"
    )
    return OutboundEmail(
        recipient=recipient,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        headers=(
            ("X-GRC-Organization-ID", str(organization_id)),
            ("X-GRC-Invitation-ID", str(invitation_id)),
        ),
    )
