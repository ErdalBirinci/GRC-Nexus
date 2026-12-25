"""Background worker that turns delivery status notifications into bounce reports."""

import asyncio
import contextlib
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.identity.bounce_dsn import parse_dsn_bounce
from app.modules.identity.bounce_inbox import BounceInbox
from app.modules.identity.email_bounces import record_email_bounce

logger = logging.getLogger(__name__)


class BounceIngestionWorker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        inbox: BounceInbox,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._inbox = inbox
        self._settings = settings
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def poll_once(self) -> int:
        processed = 0
        messages = await self._inbox.fetch_unseen()
        for uid, raw in messages:
            payload = parse_dsn_bounce(raw)
            if payload is None:
                logger.warning(
                    "Bounce inbox message ignored",
                    extra={"event": "email.dsn_ignored"},
                )
                await self._inbox.mark_seen(uid)
                continue
            permanent = False
            try:
                async with self._session_factory() as session:
                    await record_email_bounce(session, payload, request_id=None)
            except AppError as exc:
                if exc.status_code in {404, 409, 422}:
                    permanent = True
                    logger.warning(
                        "Bounce inbox message rejected",
                        extra={"event": "email.dsn_rejected", "error_code": exc.code},
                    )
                else:
                    logger.warning(
                        "Bounce inbox message will be retried",
                        extra={"event": "email.dsn_retry", "error_code": exc.code},
                    )
                    continue
            except Exception as exc:  # noqa: BLE001 - leave message unseen for retry
                logger.warning(
                    "Bounce inbox message failed",
                    extra={"event": "email.dsn_failed", "error_type": type(exc).__name__},
                )
                continue
            if permanent:
                await self._inbox.mark_seen(uid)
                continue
            await self._inbox.mark_seen(uid)
            processed += 1
        return processed

    async def run(self) -> None:
        while not self._stop.is_set():
            try:
                await self.poll_once()
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                logger.warning(
                    "Bounce ingestion iteration failed",
                    extra={"event": "email.dsn_worker_failed", "error_type": type(exc).__name__},
                )
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._stop.wait(),
                    timeout=self._settings.bounce_inbox_poll_interval_seconds,
                )
