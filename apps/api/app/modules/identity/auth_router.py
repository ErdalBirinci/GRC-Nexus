"""Authentication API routes for the OIDC login and session flow."""

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_session
from app.core.errors import AppError, error_json_response
from app.core.rate_limit import enforce_rate_limit
from app.modules.identity.schemas import (
    InvitationLoginStart,
    InvitationLoginStartRead,
    LogoutRead,
    SessionRead,
    SessionUserRead,
)
from app.modules.identity.session import (
    SESSION_TRANSACTION_PATH,
    AuthenticatedSession,
    complete_login,
    get_oidc_client,
    get_oidc_session,
    logout,
    start_login,
)

router = APIRouter(prefix="/auth", tags=["auth"])


async def _limited_oidc_session(
    request: Request, session: AsyncSession, scope: str
) -> AuthenticatedSession:
    """Apply the rate limit before session lookup so anonymous calls are covered too."""
    settings = cast(Settings, request.app.state.settings)
    await enforce_rate_limit(request=request, settings=settings, scope=scope)
    return await get_oidc_session(request, session)


async def _session_auth(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthenticatedSession:
    return await _limited_oidc_session(request, session, "auth.session")


async def _logout_auth(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthenticatedSession:
    return await _limited_oidc_session(request, session, "auth.logout")


@router.get("/login", status_code=302)
async def login(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    settings = cast(Settings, request.app.state.settings)
    await enforce_rate_limit(request=request, settings=settings, scope="auth.login")
    oidc_client = get_oidc_client(request)
    authorization_url, transaction_token = await start_login(
        request, session, settings, oidc_client
    )
    response = RedirectResponse(url=authorization_url, status_code=302)
    response.set_cookie(
        key=settings.session_transaction_cookie_name,
        value=transaction_token,
        max_age=settings.oidc_transaction_ttl_seconds,
        path=SESSION_TRANSACTION_PATH,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/invitation-login", response_model=InvitationLoginStartRead)
async def invitation_login(
    payload: InvitationLoginStart,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> InvitationLoginStartRead:
    settings = cast(Settings, request.app.state.settings)
    await enforce_rate_limit(request=request, settings=settings, scope="auth.invitation_login")
    oidc_client = get_oidc_client(request)
    authorization_url, transaction_token = await start_login(
        request,
        session,
        settings,
        oidc_client,
        invitation_token=payload.token,
    )
    response.set_cookie(
        key=settings.session_transaction_cookie_name,
        value=transaction_token,
        max_age=settings.oidc_transaction_ttl_seconds,
        path=SESSION_TRANSACTION_PATH,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return InvitationLoginStartRead(authorization_url=authorization_url)


@router.get("/callback")
async def callback(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    code: Annotated[str | None, Query(max_length=4096)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
) -> Response:
    settings = cast(Settings, request.app.state.settings)
    await enforce_rate_limit(request=request, settings=settings, scope="auth.callback")
    oidc_client = get_oidc_client(request)
    transaction_token = request.cookies.get(settings.session_transaction_cookie_name, "")
    try:
        completed = await complete_login(
            request,
            session,
            settings,
            oidc_client,
            code=code or "",
            state=state or "",
            transaction_token=transaction_token,
        )
    except AppError as exc:
        error_response = error_json_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )
        error_response.delete_cookie(
            settings.session_transaction_cookie_name,
            path=SESSION_TRANSACTION_PATH,
            secure=settings.session_cookie_secure,
            httponly=True,
            samesite="lax",
        )
        error_response.headers["Cache-Control"] = "no-store"
        return error_response

    redirect_response = RedirectResponse(url=settings.oidc_post_login_redirect, status_code=303)
    redirect_response.delete_cookie(
        settings.session_transaction_cookie_name,
        path=SESSION_TRANSACTION_PATH,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    redirect_response.set_cookie(
        key=settings.session_cookie_name,
        value=completed.session_token,
        max_age=settings.session_absolute_timeout_seconds,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    redirect_response.headers["Cache-Control"] = "no-store"
    return redirect_response


@router.get("/session", response_model=SessionRead)
async def read_session(
    response: Response,
    auth: Annotated[AuthenticatedSession, Depends(_session_auth)],
) -> SessionRead:
    response.headers["Cache-Control"] = "no-store"
    return SessionRead(
        user=SessionUserRead(
            id=auth.user_id,
            subject=auth.subject,
            email=auth.email,
            display_name=auth.display_name,
        ),
        csrf_token=auth.csrf_token,
        created_at=auth.created_at,
        last_seen_at=auth.last_seen_at,
        expires_at=auth.expires_at,
    )


@router.post("/logout", response_model=LogoutRead)
async def logout_endpoint(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
    auth: Annotated[AuthenticatedSession, Depends(_logout_auth)],
) -> LogoutRead:
    settings = cast(Settings, request.app.state.settings)
    redirect_url = await logout(request, session, settings, auth)
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return LogoutRead(redirect_url=redirect_url)
