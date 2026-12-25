"""Parse standard email delivery status notifications (DSN) into bounce reports."""

import hashlib
import re
import uuid
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr

from app.modules.identity.schemas import EmailBounceCreate, EmailBounceType

_STATUS_PATTERN = re.compile(r"^\s*([245])\.(\d{1,3})\.(\d{1,3})\b")


def _first_message(payload: object) -> EmailMessage | None:
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, EmailMessage):
                return item
        return None
    if isinstance(payload, EmailMessage):
        return payload
    return None


def _original_message(message: EmailMessage) -> EmailMessage | None:
    for part in message.walk():
        content_type = part.get_content_type()
        if content_type == "message/rfc822":
            return _first_message(part.get_payload())
        if content_type == "text/rfc822-headers":
            raw = part.get_payload(decode=True)
            if isinstance(raw, bytes):
                parsed = BytesParser(policy=policy.default).parsebytes(raw)
                if isinstance(parsed, EmailMessage):
                    return parsed
    return None


def _delivery_status(message: EmailMessage) -> tuple[str, str, str]:
    for part in message.walk():
        if part.get_content_type() != "message/delivery-status":
            continue
        blocks = part.get_payload()
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, EmailMessage):
                continue
            action = str(block.get("Action", "")).strip().lower()
            status = str(block.get("Status", "")).strip()
            if action == "failed" or status.startswith(("4.", "5.")):
                diagnostic = str(block.get("Diagnostic-Code", ""))
                return action, status, diagnostic
            if action:
                return action, status, ""
    return "", "", ""


def _reason_code(status: str, diagnostic: str) -> str:
    lowered = diagnostic.lower()
    if status.startswith(("5.1.1", "5.1.0", "5.1.10")) or "user unknown" in lowered:
        return "mailbox_unavailable"
    if status.startswith("5.2.2") or "mailbox full" in lowered or "over quota" in lowered:
        return "mailbox_full"
    if status.startswith("4.2.2"):
        return "mailbox_full"
    if status.startswith("5."):
        return "permanent_failure"
    if status.startswith("4."):
        return "temporary_failure"
    return "delivery_failed"


def _event_id(message: EmailMessage, original: EmailMessage | None, raw: bytes) -> str:
    for candidate in (
        original.get("Message-ID") if original is not None else None,
        message.get("Message-ID"),
    ):
        if candidate:
            normalized = str(candidate).strip()
            if re.fullmatch(r"[A-Za-z0-9<][A-Za-z0-9@._:<>-]{0,127}", normalized):
                return normalized
    return "dsn:" + hashlib.sha256(raw).hexdigest()


def parse_dsn_bounce(raw: bytes) -> EmailBounceCreate | None:
    message = BytesParser(policy=policy.default).parsebytes(raw)
    if not isinstance(message, EmailMessage):
        return None
    content_type = message.get_content_type()
    if content_type == "multipart/report":
        report_type = str(message.get_param("report-type", "")).lower()
        if report_type and report_type != "delivery-status":
            return None
    elif content_type != "message/delivery-status":
        return None

    action, status, diagnostic = _delivery_status(message)
    match = _STATUS_PATTERN.match(status)
    if match is None or action not in {"", "failed"}:
        return None
    status_class = match.group(1)
    if status_class not in {"4", "5"}:
        return None

    original = _original_message(message)
    if original is None:
        return None
    try:
        organization_id = uuid.UUID(str(original.get("X-GRC-Organization-ID", "")).strip())
        invitation_id = uuid.UUID(str(original.get("X-GRC-Invitation-ID", "")).strip())
    except ValueError:
        return None

    recipient = (
        parseaddr(str(original.get("To", "")))[1]
        or parseaddr(str(original.get("Delivered-To", "")))[1]
    )
    if not recipient:
        return None
    bounce_type = EmailBounceType.HARD if status_class == "5" else EmailBounceType.SOFT
    try:
        return EmailBounceCreate(
            organization_id=organization_id,
            invitation_id=invitation_id,
            recipient=recipient,
            bounce_type=bounce_type,
            reason_code=_reason_code(status, diagnostic),
            event_id=_event_id(message, original, raw),
        )
    except ValueError:
        return None
