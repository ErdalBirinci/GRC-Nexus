"""In-memory email sender for tests."""

import re

from app.core.email import EmailDeliveryError, OutboundEmail, TransientEmailDeliveryError

_TOKEN_PATTERN = re.compile(r"/invitations/accept#token=([A-Za-z0-9_-]+)")


def invitation_token_from_email(message: OutboundEmail) -> str:
    match = _TOKEN_PATTERN.search(message.text_body)
    if match is None:
        raise AssertionError("Invitation email does not contain an acceptance link.")
    return match.group(1)


class RecordingEmailSender:
    def __init__(self) -> None:
        self.messages: list[OutboundEmail] = []
        self.fail_delivery = False
        self.transient_failures = 0

    async def send(self, message: OutboundEmail) -> None:
        if self.transient_failures > 0:
            self.transient_failures -= 1
            raise TransientEmailDeliveryError("Simulated transient delivery failure.")
        if self.fail_delivery:
            raise EmailDeliveryError("Simulated permanent delivery failure.")
        self.messages.append(message)

    async def aclose(self) -> None:
        return None
