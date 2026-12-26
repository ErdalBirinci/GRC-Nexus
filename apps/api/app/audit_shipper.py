"""Deliver audit events from PostgreSQL to an independent append-only sink.

Operator command::

    python -m app.audit_shipper --once
    python -m app.audit_shipper

The worker uses ``DATABASE_ADMIN_URL`` (or a dedicated RLS-bypass role) and
switches to an explicit tenant context for every batch. Delivery is
at-least-once; each record carries the ``audit_event_id`` so a collector can
deduplicate by event ID. Payloads and tokens are never written to logs.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr, ValidationError
from sqlalchemy import DateTime, Integer, String, Uuid, and_, or_, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base
from app.core.config import Settings, get_settings
from app.core.database import create_engine, create_session_factory
from app.core.logging import configure_logging
from app.core.metrics import increment_metrics
from app.core.tenant_context import set_current_tenant_setting
from app.modules.organizations.models import Organization

logger = logging.getLogger("grc_nexus.audit.outbox_shipper")

MAX_DELIVERY_ATTEMPTS = 10
RETRY_BASE_SECONDS = 5
RETRY_MAX_SECONDS = 3600
MAX_COLLECTOR_RESPONSE_BYTES = 65_536
DEFAULT_POLL_SECONDS = 5.0
_SAFE_PAYLOAD_KEYS = frozenset(
    {
        "audit_event_id",
        "tenant_id",
        "action",
        "entity_type",
        "entity_id",
        "actor_user_id",
        "actor_membership_id",
        "occurred_at",
        "request_id",
        "safe_metadata",
    }
)


class ShipperConfigError(RuntimeError):
    """Raised when required operator configuration is missing or unsafe."""


class DeliveryError(RuntimeError):
    """A delivery failure with a bounded, non-secret error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code[:300]


class AuditOutbox(Base):
    """Transactional outbox row populated by the audit_events trigger."""

    __tablename__ = "audit_outbox"
    __table_args__ = ()

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_event_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@dataclass(frozen=True)
class OutboxMessage:
    outbox_id: uuid.UUID
    tenant_id: uuid.UUID
    audit_event_id: uuid.UUID
    payload: dict[str, object]
    attempts: int
    created_at: datetime


@dataclass
class ShipperResult:
    tenants: int = 0
    claimed: int = 0
    shipped: int = 0
    failed: int = 0
    dead_lettered: int = 0


class DeliverySink(Protocol):
    async def deliver(self, messages: Sequence[OutboxMessage]) -> None: ...

    async def aclose(self) -> None: ...


def safe_error_code(exc: BaseException) -> str:
    if isinstance(exc, DeliveryError):
        return exc.code[:300]
    return type(exc).__name__[:300]


def retry_delay_seconds(attempts: int) -> int:
    """Return exponential backoff for the given attempt count (1-based)."""

    exponent = max(0, attempts - 1)
    delay: int = RETRY_BASE_SECONDS * (2**exponent)
    return min(delay, RETRY_MAX_SECONDS)


def next_failure_state(attempts: int, now: datetime, max_attempts: int) -> tuple[str, datetime]:
    """Return the status and next eligible time after a failed delivery."""

    if attempts >= max_attempts:
        return "dead_letter", now
    return "pending", now + timedelta(seconds=retry_delay_seconds(attempts))


def delivery_record(message: OutboxMessage) -> dict[str, object]:
    """Return an allowlisted delivery payload for one outbox message."""

    record: dict[str, object] = {
        key: value for key, value in message.payload.items() if key in _SAFE_PAYLOAD_KEYS
    }
    record["outbox_id"] = str(message.outbox_id)
    record["audit_event_id"] = str(message.audit_event_id)
    record["tenant_id"] = str(message.tenant_id)
    return record


class FileDeliverySink:
    """Append-only local JSONL sink for local and test use."""

    def __init__(self, path: Path) -> None:
        self._path = path

    async def deliver(self, messages: Sequence[OutboxMessage]) -> None:
        try:
            self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            lines = [
                json.dumps(delivery_record(message), ensure_ascii=False, default=str) + "\n"
                for message in messages
            ]
            payload = "".join(lines).encode("utf-8")
            descriptor = os.open(
                self._path,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                0o600,
            )
            with os.fdopen(descriptor, "ab") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
        except OSError as exc:
            raise DeliveryError("file_write_failed") from exc

    async def aclose(self) -> None:
        return None


def validate_collector_url(url: str) -> str:
    normalized = url.strip()
    if not normalized:
        raise ShipperConfigError("AUDIT_SHIPPER_URL must not be blank.")
    parts = urlsplit(normalized)
    if parts.scheme != "https" or not parts.netloc or not parts.hostname:
        raise ShipperConfigError("AUDIT_SHIPPER_URL must be an https URL.")
    if parts.username is not None or parts.password is not None:
        raise ShipperConfigError("AUDIT_SHIPPER_URL must not include credentials.")
    if parts.fragment:
        raise ShipperConfigError("AUDIT_SHIPPER_URL must not include a fragment.")
    return normalized


class HttpsDeliverySink:
    """HTTPS collector sink with bounded responses and no redirect following."""

    def __init__(
        self,
        url: str,
        token: SecretStr | None,
        *,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._url = validate_collector_url(url)
        self._token = token
        self._client = httpx.AsyncClient(
            timeout=timeout_seconds,
            follow_redirects=False,
            transport=transport,
        )

    async def deliver(self, messages: Sequence[OutboxMessage]) -> None:
        events = [delivery_record(message) for message in messages]
        ids = ",".join(message.outbox_id.hex for message in messages)
        batch_key = hashlib.sha256(ids.encode("ascii")).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "Idempotency-Key": f"batch-{batch_key}",
        }
        if self._token is not None and self._token.get_secret_value().strip():
            headers["Authorization"] = f"Bearer {self._token.get_secret_value().strip()}"
        try:
            async with self._client.stream(
                "POST",
                self._url,
                json={"events": events},
                headers=headers,
            ) as response:
                status_code = response.status_code
                content_length = response.headers.get("content-length")
                if (
                    content_length is not None
                    and content_length.isdigit()
                    and int(content_length) > MAX_COLLECTOR_RESPONSE_BYTES
                ):
                    raise DeliveryError("collector_response_too_large")
                received = 0
                async for chunk in response.aiter_bytes():
                    received += len(chunk)
                    if received > MAX_COLLECTOR_RESPONSE_BYTES:
                        raise DeliveryError("collector_response_too_large")
        except DeliveryError:
            raise
        except httpx.TimeoutException as exc:
            raise DeliveryError("collector_timeout") from exc
        except httpx.HTTPError as exc:
            raise DeliveryError(f"collector_{type(exc).__name__.lower()}"[:300]) from exc

        if not 200 <= status_code < 300:
            raise DeliveryError(f"collector_http_{status_code}")

    async def aclose(self) -> None:
        await self._client.aclose()


def build_delivery_sink(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> DeliverySink:
    if settings.audit_shipper_url and settings.audit_shipper_url.strip():
        return HttpsDeliverySink(
            settings.audit_shipper_url,
            settings.audit_shipper_token,
            timeout_seconds=settings.audit_shipper_timeout_seconds,
            transport=transport,
        )
    file_path = settings.audit_shipper_file_path.strip()
    if file_path:
        return FileDeliverySink(Path(file_path).expanduser())
    raise ShipperConfigError(
        "AUDIT_SHIPPER_URL or AUDIT_SHIPPER_FILE_PATH is required for audit shipping."
    )


async def _list_tenant_ids(
    session_factory: async_sessionmaker[AsyncSession],
) -> list[uuid.UUID]:
    async with session_factory() as session, session.begin():
        can_bypass_rls = await session.scalar(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
        if can_bypass_rls is not True:
            raise ShipperConfigError(
                "DATABASE_ADMIN_URL must use a role with RLS bypass (superuser or BYPASSRLS)."
            )
        return list(await session.scalars(select(Organization.id).order_by(Organization.id)))


def _message_from_row(row: AuditOutbox) -> OutboxMessage:
    return OutboxMessage(
        outbox_id=row.id,
        tenant_id=row.tenant_id,
        audit_event_id=row.audit_event_id,
        payload=dict(row.payload),
        attempts=row.attempts,
        created_at=row.created_at,
    )


async def _claim_batch(
    session_factory: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    now: datetime,
    batch_size: int,
    lease_seconds: int,
    worker_id: str,
) -> list[OutboxMessage]:
    lease_cutoff = now - timedelta(seconds=lease_seconds)
    async with session_factory() as session, session.begin():
        await set_current_tenant_setting(session, tenant_id)
        rows = list(
            await session.scalars(
                select(AuditOutbox)
                .where(
                    AuditOutbox.tenant_id == tenant_id,
                    or_(
                        and_(
                            AuditOutbox.status == "pending",
                            AuditOutbox.available_at <= now,
                        ),
                        and_(
                            AuditOutbox.status == "leased",
                            AuditOutbox.locked_at.is_not(None),
                            AuditOutbox.locked_at <= lease_cutoff,
                        ),
                    ),
                )
                .order_by(AuditOutbox.created_at, AuditOutbox.id)
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
        )
        messages = [_message_from_row(row) for row in rows]
        for row in rows:
            row.status = "leased"
            row.locked_at = now
            row.locked_by = worker_id
        return messages


async def _record_outcome(
    session_factory: async_sessionmaker[AsyncSession],
    tenant_id: uuid.UUID,
    messages: Sequence[OutboxMessage],
    *,
    success: bool,
    error_code: str | None,
    now: datetime,
    max_attempts: int,
) -> tuple[int, int]:
    shipped = 0
    dead_lettered = 0
    async with session_factory() as session, session.begin():
        await set_current_tenant_setting(session, tenant_id)
        by_id = {message.outbox_id: message for message in messages}
        rows = list(
            await session.scalars(
                select(AuditOutbox)
                .where(
                    AuditOutbox.tenant_id == tenant_id,
                    AuditOutbox.id.in_(list(by_id)),
                )
                .with_for_update()
            )
        )
        for row in rows:
            message = by_id[row.id]
            attempts = message.attempts + 1
            row.attempts = attempts
            if success:
                row.status = "shipped"
                row.shipped_at = now
                row.last_error = None
                row.locked_at = None
                row.locked_by = None
                shipped += 1
            else:
                next_status, next_available = next_failure_state(attempts, now, max_attempts)
                row.status = next_status
                row.available_at = next_available
                row.last_error = (error_code or "delivery_failed")[:300]
                row.locked_at = None
                row.locked_by = None
                if next_status == "dead_letter":
                    dead_lettered += 1
        if not success and rows:
            await increment_metrics(session, {"audit_shipper_failures_total": 1})
    return shipped, dead_lettered


async def process_once(
    settings: Settings,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    now: datetime | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    worker_id: str | None = None,
    max_attempts: int = MAX_DELIVERY_ATTEMPTS,
) -> ShipperResult:
    """Claim and deliver one batch per tenant that has eligible outbox rows."""

    reference = now or datetime.now(UTC)
    reference = (
        reference.replace(tzinfo=UTC) if reference.tzinfo is None else reference.astimezone(UTC)
    )
    sink = build_delivery_sink(settings, transport=transport)
    owns_engine = False
    engine = None
    if session_factory is None:
        if not settings.database_admin_url:
            await sink.aclose()
            raise ShipperConfigError("DATABASE_ADMIN_URL is required for audit shipping.")
        engine = create_engine(settings, admin=True)
        session_factory = create_session_factory(engine)
        owns_engine = True
    worker = worker_id or f"audit-shipper-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    result = ShipperResult()
    try:
        tenant_ids = await _list_tenant_ids(session_factory)
        result.tenants = len(tenant_ids)
        for tenant_id in tenant_ids:
            messages = await _claim_batch(
                session_factory,
                tenant_id,
                reference,
                settings.audit_shipper_batch_size,
                settings.audit_shipper_lease_seconds,
                worker,
            )
            if not messages:
                continue
            result.claimed += len(messages)
            try:
                await sink.deliver(messages)
                success = True
                error_code: str | None = None
            except Exception as exc:  # noqa: BLE001 - one sink failure must not stop other tenants
                success = False
                error_code = safe_error_code(exc)
                logger.warning(
                    "Audit outbox delivery failed: tenant=%s count=%s error_code=%s",
                    tenant_id,
                    len(messages),
                    error_code,
                )
            shipped, dead = await _record_outcome(
                session_factory,
                tenant_id,
                messages,
                success=success,
                error_code=error_code,
                now=reference,
                max_attempts=max_attempts,
            )
            result.shipped += shipped
            if not success:
                result.failed += len(messages)
                result.dead_lettered += dead
    finally:
        await sink.aclose()
        if owns_engine and engine is not None:
            await engine.dispose()
    return result


async def _run(settings: Settings, *, once: bool) -> ShipperResult:
    if not settings.database_admin_url:
        raise ShipperConfigError("DATABASE_ADMIN_URL is required for audit shipping.")
    if not once:
        if not settings.audit_shipper_enabled:
            raise ShipperConfigError(
                "AUDIT_SHIPPER_ENABLED must be true to run the audit shipper loop."
            )
        while True:
            try:
                await process_once(settings)
            except SQLAlchemyError:
                logger.exception("Audit shipper poll failed with a database error.")
            await asyncio.sleep(DEFAULT_POLL_SECONDS)
    return await process_once(settings)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ship audit outbox events to a safe sink.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one batch per tenant and exit (works even when disabled).",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        settings = get_settings()
        configure_logging(settings.log_level)
        result = asyncio.run(_run(settings, once=bool(args.once)))
    except ValidationError:
        print(
            "Audit shipper failed: invalid configuration. Check the API settings.",
            file=sys.stderr,
        )
        return 1
    except ShipperConfigError as exc:
        print(f"Audit shipper failed: {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Audit shipper failed: database error ({type(exc).__name__}). "
            "Check DATABASE_ADMIN_URL and that the migrations are applied.",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 130
    print(
        f"Audit shipper run complete: tenants={result.tenants} claimed={result.claimed} "
        f"shipped={result.shipped} failed={result.failed} dead_lettered={result.dead_lettered}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
