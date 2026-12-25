"""Read delivery status notifications from an operator-configured IMAP mailbox."""

import asyncio
import contextlib
import imaplib
from typing import Protocol

from app.core.config import Settings


class BounceInbox(Protocol):
    async def fetch_unseen(self) -> list[tuple[str, bytes]]: ...

    async def mark_seen(self, uid: str) -> None: ...

    async def aclose(self) -> None: ...


class ImapBounceInbox:
    """Stateless IMAP reader using UID operations and PEEK fetches."""

    def __init__(self, settings: Settings) -> None:
        if (
            settings.bounce_inbox_host is None
            or settings.bounce_inbox_username is None
            or settings.bounce_inbox_password is None
        ):
            raise ValueError("Bounce inbox configuration is incomplete.")
        self._host = settings.bounce_inbox_host
        self._port = settings.bounce_inbox_port
        self._username = settings.bounce_inbox_username
        self._password = settings.bounce_inbox_password.get_secret_value()
        self._mailbox = settings.bounce_inbox_mailbox
        self._timeout = settings.smtp_timeout_seconds

    def _connect(self) -> imaplib.IMAP4:
        client: imaplib.IMAP4 = imaplib.IMAP4_SSL(self._host, self._port, timeout=self._timeout)
        client.login(self._username, self._password)
        return client

    def _fetch_unseen_sync(self) -> list[tuple[str, bytes]]:
        client = self._connect()
        try:
            status, _ = client.select(self._mailbox)
            if status != "OK":
                raise imaplib.IMAP4.error("Bounce mailbox selection failed.")
            status, data = client.uid("search", "UNSEEN")
            if status != "OK" or not data or not isinstance(data[0], bytes):
                return []
            uids = data[0].split()
            messages: list[tuple[str, bytes]] = []
            for raw_uid in uids:
                uid = raw_uid.decode("ascii", errors="ignore")
                if not uid:
                    continue
                status, fetched = client.uid("fetch", uid, "(BODY.PEEK[])")
                if status != "OK" or not fetched:
                    continue
                for item in fetched:
                    if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                        messages.append((uid, item[1]))
                        break
            return messages
        finally:
            with contextlib.suppress(imaplib.IMAP4.error, OSError):
                client.logout()

    def _mark_seen_sync(self, uid: str) -> None:
        client = self._connect()
        try:
            status, _ = client.select(self._mailbox)
            if status != "OK":
                raise imaplib.IMAP4.error("Bounce mailbox selection failed.")
            status, _ = client.uid("store", uid, "+FLAGS", r"(\Seen)")
            if status != "OK":
                raise imaplib.IMAP4.error("Bounce mailbox update failed.")
        finally:
            with contextlib.suppress(imaplib.IMAP4.error, OSError):
                client.logout()

    async def fetch_unseen(self) -> list[tuple[str, bytes]]:
        return await asyncio.to_thread(self._fetch_unseen_sync)

    async def mark_seen(self, uid: str) -> None:
        await asyncio.to_thread(self._mark_seen_sync, uid)

    async def aclose(self) -> None:
        return None
