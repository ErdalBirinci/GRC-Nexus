"""Database engine, session factory, tenant request session and health checks."""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import cast

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings

logger = logging.getLogger(__name__)

DatabaseHealthChecker = Callable[[], Awaitable[bool]]


def create_engine(settings: Settings, *, admin: bool = False) -> AsyncEngine:
    url = settings.migration_database_url if admin else settings.database_url
    return create_async_engine(
        url,
        pool_pre_ping=True,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
        connect_args={"timeout": settings.database_health_timeout_seconds},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield one request session. Services commit their own transactions."""

    session_factory = cast(async_sessionmaker[AsyncSession], request.app.state.session_factory)
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def verify_runtime_database_role(engine: AsyncEngine) -> None:
    """Refuse to serve requests when the runtime role can bypass RLS."""

    async with engine.connect() as connection:
        role = (
            await connection.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
        ).one_or_none()
        if role is None or role.rolsuper or role.rolbypassrls:
            raise RuntimeError("The runtime database role must not be a superuser or bypass RLS.")

        owns_tenant_table = await connection.scalar(
            text(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    JOIN pg_roles r ON r.oid = c.relowner
                    WHERE n.nspname = 'public'
                      AND r.rolname = current_user
                      AND c.relname IN (
                          'organizations',
                          'organization_memberships',
                          'roles',
                          'role_permissions',
                          'membership_roles',
                          'audit_events',
                          'oidc_login_transactions',
                          'user_sessions',
                          'frameworks',
                          'requirements',
                          'controls',
                          'control_requirement_mappings',
                          'control_assessments',
                          'control_status_history',
                          'soa_entries',
                          'invitation_email_outbox',
                          'invitation_email_rate_limits',
                          'failed_email_addresses',
                          'email_bounce_reports',
                          'invitation_email_reminders',
                          'application_metrics',
                          'risk_categories',
                          'risks',
                          'risk_controls',
                          'risk_treatments',
                          'risk_status_history',
                          'evidence_items',
                          'evidence_versions',
                          'documents',
                          'document_versions',
                          'audits',
                          'audit_controls',
                          'audit_tests',
                          'findings',
                          'actions',
                          'action_comments',
                          'action_evidence_links'
                      )
                )
                """
            )
        )
        if owns_tenant_table:
            raise RuntimeError("The runtime database role must not own tenant tables.")


async def check_database(engine: AsyncEngine, timeout_seconds: float) -> bool:
    """Return True when PostgreSQL answers a simple query inside the timeout."""

    try:
        async with asyncio.timeout(timeout_seconds):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - health checks must return a status, not raise
        logger.warning(
            "Database health check failed",
            extra={"event": "database.health_failed", "error_type": type(exc).__name__},
        )
        return False
    return True
