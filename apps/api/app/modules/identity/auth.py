"""Development-only local identity provider and error helpers.

OIDC authentication uses the session flow in ``session.py``. This module keeps the
isolated local development adapter used only when ``AUTH_MODE=dev`` in local/test.
"""

import re
from typing import Protocol

from fastapi import Request

from app.core.config import AuthMode, Settings
from app.core.errors import AppError

DEV_IDENTITY_HEADER = "X-Dev-User"
_SUBJECT_PATTERN = re.compile(r"^[A-Za-z0-9._:@-]{3,128}$")


def authentication_required() -> AppError:
    return AppError(401, "authentication_required", "Authentication is required.")


def authentication_failed() -> AppError:
    return AppError(401, "authentication_failed", "Authentication failed.")


class IdentityProvider(Protocol):
    def subject_from_request(self, request: Request) -> str: ...


class DisabledIdentityProvider:
    def subject_from_request(self, request: Request) -> str:
        raise authentication_required()


class DevIdentityProvider:
    """Development-only header identity. Settings reject this mode outside local/test."""

    def subject_from_request(self, request: Request) -> str:
        subject = request.headers.get(DEV_IDENTITY_HEADER, "").strip()
        if not _SUBJECT_PATTERN.fullmatch(subject):
            raise authentication_required()
        return subject


def get_identity_provider(settings: Settings) -> IdentityProvider:
    if settings.auth_mode is AuthMode.DEV:
        return DevIdentityProvider()
    if settings.auth_mode is AuthMode.DISABLED:
        return DisabledIdentityProvider()
    raise RuntimeError("OIDC authentication uses the OIDC session flow.")
