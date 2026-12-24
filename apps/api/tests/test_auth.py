import uuid

import pytest
from starlette.requests import Request

from app.core.config import AppEnvironment, AuthMode, Settings
from app.core.errors import AppError
from app.core.permissions import PermissionCode
from app.core.tenant_context import CurrentUser, TenantContext
from app.modules.identity.auth import (
    DEV_IDENTITY_HEADER,
    DevIdentityProvider,
    DisabledIdentityProvider,
    get_identity_provider,
)


def request_with_dev_user(value: str | None) -> Request:
    headers = [] if value is None else [(DEV_IDENTITY_HEADER.lower().encode(), value.encode())]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers})


def test_dev_identity_provider_reads_valid_header() -> None:
    assert DevIdentityProvider().subject_from_request(request_with_dev_user("dev-acme-admin")) == (
        "dev-acme-admin"
    )


@pytest.mark.parametrize("value", [None, "", "bad value!", "ab", "a" * 129])
def test_dev_identity_provider_rejects_invalid_subject(value: str | None) -> None:
    with pytest.raises(AppError) as exc_info:
        DevIdentityProvider().subject_from_request(request_with_dev_user(value))

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "authentication_required"


def test_disabled_identity_provider_rejects_dev_header() -> None:
    with pytest.raises(AppError) as exc_info:
        DisabledIdentityProvider().subject_from_request(request_with_dev_user("dev-acme-admin"))

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "authentication_required"


def test_identity_provider_selection_by_auth_mode() -> None:
    def settings_for(mode: AuthMode) -> Settings:
        return Settings(_env_file=None, app_env=AppEnvironment.TEST, auth_mode=mode)

    assert isinstance(
        get_identity_provider(settings_for(AuthMode.DISABLED)), DisabledIdentityProvider
    )
    assert isinstance(get_identity_provider(settings_for(AuthMode.DEV)), DevIdentityProvider)

    oidc_settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        auth_mode=AuthMode.OIDC,
        oidc_issuer_url="https://idp.example.test",
        oidc_client_id="test-client",
        oidc_client_secret="test-secret",
        oidc_redirect_uri="http://testserver/api/v1/auth/callback",
    )
    with pytest.raises(RuntimeError, match="OIDC session flow"):
        get_identity_provider(oidc_settings)


def test_tenant_context_requires_permission() -> None:
    user = CurrentUser(
        id=uuid.uuid4(),
        subject="dev-test",
        email="test@synthetic.test",
        display_name="Synthetic User",
    )
    context = TenantContext(
        organization_id=uuid.uuid4(),
        organization_name="Synthetic Org",
        user=user,
        membership_id=uuid.uuid4(),
        role_ids=frozenset(),
        role_names=("Member",),
        permissions=frozenset({PermissionCode.ORGANIZATION_READ.value}),
        request_id="req-auth-0001",
    )

    context.require(PermissionCode.ORGANIZATION_READ)
    with pytest.raises(AppError) as exc_info:
        context.require(PermissionCode.ROLE_MANAGE)
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "permission_denied"
