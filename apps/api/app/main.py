"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import AuthMode, Settings, get_settings
from app.core.database import (
    check_database,
    create_engine,
    create_session_factory,
    verify_runtime_database_role,
)
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.modules.identity.oidc import OidcClient
from app.modules.identity.session import csrf_protection


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API application. Tests pass explicit settings."""

    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)
    engine = create_engine(app_settings)
    oidc_client: OidcClient | None = None
    if app_settings.auth_mode is AuthMode.OIDC:
        oidc_http_client = httpx.AsyncClient(
            timeout=app_settings.oidc_http_timeout_seconds,
            follow_redirects=False,
        )
        oidc_client = OidcClient(app_settings, oidc_http_client)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            await verify_runtime_database_role(engine)
            yield
        finally:
            if oidc_client is not None:
                await oidc_client.aclose()
            await engine.dispose()

    docs_enabled = app_settings.api_docs_enabled
    app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        description=(
            "GRC Nexus API. Phase 1 tenant foundation and Phase 2 ISMS catalog, "
            "controls, assessments and Statement of Applicability with PostgreSQL "
            "row-level security."
        ),
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url="/api/redoc" if docs_enabled else None,
        openapi_url="/api/v1/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
        openapi_tags=[
            {
                "name": "health",
                "description": "Liveness and readiness checks for operations and the web client.",
            },
            {
                "name": "organizations",
                "description": "Current user's organizations and active tenant organization.",
            },
            {
                "name": "auth",
                "description": "OIDC login, server-managed sessions and logout.",
            },
            {
                "name": "identity",
                "description": "Organization memberships, roles and permissions.",
            },
            {
                "name": "audit",
                "description": "Append-only, tenant-scoped audit events.",
            },
            {
                "name": "isms",
                "description": "Framework catalog, controls, mappings, assessments and SoA.",
            },
        ],
    )

    app.state.settings = app_settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.oidc_client = oidc_client
    app.state.database_health_checker = lambda: check_database(
        engine, app_settings.database_health_timeout_seconds
    )

    # add_middleware runs the last added middleware first. RequestContextMiddleware
    # sits inside CORS and security headers so its 500 response keeps both sets.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Accept",
            "Content-Type",
            "Authorization",
            "X-Request-ID",
            "X-Dev-User",
            "X-CSRF-Token",
        ],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(SecurityHeadersMiddleware, hsts=app_settings.is_hsts_enabled)

    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1", dependencies=[Depends(csrf_protection)])
    return app


app = create_app()
