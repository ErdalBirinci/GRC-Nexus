"""Durable PostgreSQL-backed rate limiting for authentication entry points."""

import hashlib
import math
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError

_RATE_LIMIT_UPSERT = text(
    """
    INSERT INTO api_rate_limits (key, window_start, count, updated_at)
    VALUES (:key, :now, 1, :now)
    ON CONFLICT (key) DO UPDATE SET
        count = CASE
            WHEN api_rate_limits.window_start <= :window_cutoff THEN 1
            ELSE api_rate_limits.count + 1
        END,
        window_start = CASE
            WHEN api_rate_limits.window_start <= :window_cutoff THEN :now
            ELSE api_rate_limits.window_start
        END,
        updated_at = :now
    RETURNING count, window_start
    """
)


def hash_rate_limit_identifier(value: str) -> str:
    """Hash a sensitive identifier before it can become part of a rate-limit key."""

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def rate_limit_key(scope: str, client_host: str, *, identifier: str | None = None) -> str:
    """Build a bounded key from a route scope, client host and optional opaque identifier."""

    host = client_host.strip() or "unknown"
    if identifier is None:
        return f"{scope}:{host}"
    return f"{scope}:{host}:{hash_rate_limit_identifier(identifier)}"


def client_host_from_request(request: Request) -> str:
    if request.client is None or not request.client.host:
        return "unknown"
    return request.client.host


def compute_retry_after(window_start: datetime, *, now: datetime, window_seconds: int) -> int:
    expires_at = window_start + timedelta(seconds=window_seconds)
    return max(1, math.ceil((expires_at - now).total_seconds()))


def evaluate_rate_limit(
    *,
    count: int,
    window_start: datetime,
    max_requests: int,
    window_seconds: int,
    now: datetime,
) -> int | None:
    """Return Retry-After seconds when the limit is exceeded, otherwise None."""

    if count <= max_requests:
        return None
    return compute_retry_after(window_start, now=now, window_seconds=window_seconds)


async def consume_rate_limit(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    key: str,
    max_requests: int,
    window_seconds: int,
    now: datetime | None = None,
) -> int | None:
    """Atomically increment a fixed-window counter and return Retry-After if exceeded."""

    current = now or datetime.now(UTC)
    window_cutoff = current - timedelta(seconds=window_seconds)
    async with session_factory() as session:
        row = (
            await session.execute(
                _RATE_LIMIT_UPSERT,
                {
                    "key": key,
                    "now": current,
                    "window_cutoff": window_cutoff,
                },
            )
        ).one()
        await session.commit()
    count = int(row[0])
    window_start = row[1]
    return evaluate_rate_limit(
        count=count,
        window_start=window_start,
        max_requests=max_requests,
        window_seconds=window_seconds,
        now=current,
    )


async def enforce_rate_limit(
    *,
    request: Request,
    settings: Settings,
    scope: str,
    identifier: str | None = None,
) -> None:
    if not settings.auth_rate_limit_enabled:
        return

    session_factory = getattr(request.app.state, "session_factory", None)
    if session_factory is None:
        raise AppError(
            503,
            "service_unavailable",
            "The service is temporarily unavailable.",
        )

    key = rate_limit_key(scope, client_host_from_request(request), identifier=identifier)
    retry_after = await consume_rate_limit(
        session_factory,
        key=key,
        max_requests=settings.auth_rate_limit_max_requests,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    if retry_after is not None:
        raise AppError(
            429,
            "rate_limited",
            "Too many requests. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
