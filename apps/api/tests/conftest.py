"""Shared test fixtures. Integration fixtures live in tests/integration/conftest.py."""

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import AppEnvironment, AuthMode, Settings
from app.main import create_app

TEST_DATABASE_URL = (
    "postgresql+asyncpg://grc_nexus:test_only_not_a_secret@127.0.0.1:5432/grc_nexus_test"
)

_APP_ENV_KEYS = (
    "APP_NAME",
    "APP_VERSION",
    "APP_ENV",
    "AUTH_MODE",
    "DATABASE_URL",
    "DATABASE_ADMIN_URL",
    "CORS_ORIGINS",
    "LOG_LEVEL",
    "API_DOCS_ENABLED",
    "DATABASE_HEALTH_TIMEOUT_SECONDS",
    "DATABASE_POOL_SIZE",
    "DATABASE_MAX_OVERFLOW",
    "DATABASE_POOL_TIMEOUT_SECONDS",
    "OIDC_ISSUER_URL",
    "OIDC_CLIENT_ID",
    "OIDC_CLIENT_SECRET",
    "OIDC_REDIRECT_URI",
    "OIDC_SCOPES",
    "OIDC_POST_LOGIN_REDIRECT",
    "OIDC_POST_LOGOUT_REDIRECT",
    "OIDC_HTTP_TIMEOUT_SECONDS",
    "OIDC_JWKS_CACHE_SECONDS",
    "OIDC_CLOCK_SKEW_SECONDS",
    "OIDC_TRANSACTION_TTL_SECONDS",
    "INVITATION_TOKEN_TTL_SECONDS",
    "APP_PUBLIC_URL",
    "EMAIL_FROM",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_SECURITY",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_TIMEOUT_SECONDS",
    "EMAIL_WORKER_ENABLED",
    "EMAIL_WORKER_POLL_INTERVAL_SECONDS",
    "EMAIL_WORKER_MAX_ATTEMPTS",
    "EMAIL_WORKER_RETRY_BASE_SECONDS",
    "EMAIL_WORKER_RETRY_MAX_SECONDS",
    "EMAIL_WORKER_LEASE_SECONDS",
    "INVITATION_EMAIL_RATE_LIMIT_MAX_SENDS",
    "INVITATION_EMAIL_RATE_LIMIT_WINDOW_SECONDS",
    "INVITATION_RESEND_COOLDOWN_SECONDS",
    "BOUNCE_WEBHOOK_SECRET",
    "EVIDENCE_STORAGE_BACKEND",
    "EVIDENCE_STORAGE_PATH",
    "EVIDENCE_S3_ENDPOINT_URL",
    "EVIDENCE_S3_BUCKET",
    "EVIDENCE_S3_ACCESS_KEY",
    "EVIDENCE_S3_SECRET_KEY",
    "EVIDENCE_S3_REGION",
    "EVIDENCE_S3_TIMEOUT_SECONDS",
    "EVIDENCE_MAX_UPLOAD_BYTES",
    "SESSION_COOKIE_NAME",
    "SESSION_TRANSACTION_COOKIE_NAME",
    "SESSION_COOKIE_SECURE",
    "SESSION_IDLE_TIMEOUT_SECONDS",
    "SESSION_ABSOLUTE_TIMEOUT_SECONDS",
)


@pytest.fixture(autouse=True)
def clear_app_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep unit tests independent of a developer's .env or shell environment."""

    for key in _APP_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.DISABLED,
        database_url=TEST_DATABASE_URL,
        cors_origins="http://allowed.example",
        log_level="WARNING",
        api_docs_enabled=True,
    )


@pytest.fixture
async def app(test_settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(test_settings)
    application.state.database_health_checker = AsyncMock(return_value=True)
    yield application
    await application.state.engine.dispose()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client
