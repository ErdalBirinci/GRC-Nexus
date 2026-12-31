import uuid

import pytest
from pydantic import ValidationError

from app import provision
from app.core.config import AppEnvironment, AuthMode, Settings
from app.modules.identity.service import DEFAULT_ROLE_DEFINITIONS
from app.provision import (
    _ADDITIONAL_ROLE_PERMISSIONS,
    ProvisioningError,
    ProvisioningResult,
    build_provisioning_spec,
    main,
    provision_with_settings,
)
from app.seed import (
    PHASE2_ROLE_PERMISSION_GRANTS,
    PHASE3_ROLE_PERMISSION_GRANTS,
    PHASE4_DOCUMENT_ROLE_PERMISSION_GRANTS,
    PHASE4_ROLE_PERMISSION_GRANTS,
    PHASE5_ROLE_PERMISSION_GRANTS,
    PHASE6_ROLE_PERMISSION_GRANTS,
    PHASE8_ROLE_PERMISSION_GRANTS,
    PHASE9_ROLE_PERMISSION_GRANTS,
    PHASE10_ROLE_PERMISSION_GRANTS,
    PHASE11_ROLE_PERMISSION_GRANTS,
    PHASE12_ROLE_PERMISSION_GRANTS,
    PHASE13_ROLE_PERMISSION_GRANTS,
    PHASE15_ROLE_PERMISSION_GRANTS,
)

APP_URL = "postgresql+asyncpg://grc_nexus_app:app_pw@db.test:5432/grc_nexus"
ADMIN_URL = "postgresql+asyncpg://grc_nexus_migrator:admin_pw@db.test:5432/grc_nexus"


def valid_args() -> list[str]:
    return [
        "--organization-name",
        "Acme GmbH",
        "--organization-slug",
        "acme",
        "--admin-email",
        "Admin@Acme.test",
        "--admin-subject",
        "oidc|admin-1",
        "--admin-display-name",
        "Acme Admin",
    ]


def local_settings(*, admin_url: str | None = None) -> Settings:
    return Settings(
        _env_file=None,
        app_env=AppEnvironment.LOCAL,
        auth_mode=AuthMode.DISABLED,
        database_url=APP_URL,
        database_admin_url=admin_url,
        log_level="WARNING",
    )


def test_build_provisioning_spec_normalizes_and_validates_input() -> None:
    spec = build_provisioning_spec(
        organization_name="  Acme GmbH  ",
        organization_slug=" acme ",
        admin_email=" Admin@Acme.test ",
        admin_subject=" oidc|admin-1 ",
        admin_display_name=" Acme Admin ",
    )

    assert spec.organization_name == "Acme GmbH"
    assert spec.organization_slug == "acme"
    assert spec.admin_email == "admin@acme.test"
    assert spec.admin_subject == "oidc|admin-1"
    assert spec.admin_display_name == "Acme Admin"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"organization_slug": "Bad Slug"}, "slug"),
        ({"organization_slug": "acme--bad"}, "slug"),
        ({"organization_slug": "a" * 101}, "slug"),
        ({"organization_name": " "}, "Organization name"),
        ({"organization_name": "a" * 201}, "Organization name"),
        ({"admin_email": "not-an-email"}, "email"),
        ({"admin_email": "a@" + "b" * 320}, "email"),
        ({"admin_subject": " "}, "Admin subject"),
        ({"admin_subject": "s" * 256}, "Admin subject"),
        ({"admin_display_name": " "}, "display name"),
        ({"admin_display_name": "n" * 201}, "display name"),
    ],
)
def test_build_provisioning_spec_rejects_invalid_values(
    overrides: dict[str, str], message: str
) -> None:
    values = {
        "organization_name": "Acme GmbH",
        "organization_slug": "acme",
        "admin_email": "admin@acme.test",
        "admin_subject": "oidc|admin-1",
        "admin_display_name": "Acme Admin",
    }
    values.update(overrides)

    with pytest.raises(ProvisioningError, match=message):
        build_provisioning_spec(**values)


def test_parser_requires_all_flags() -> None:
    with pytest.raises(SystemExit) as exc_info:
        provision.build_parser().parse_args([])

    assert exc_info.value.code == 2


@pytest.mark.asyncio
async def test_provision_with_settings_requires_database_admin_url() -> None:
    spec = build_provisioning_spec(
        organization_name="Acme GmbH",
        organization_slug="acme",
        admin_email="admin@acme.test",
        admin_subject="oidc|admin-1",
        admin_display_name="Acme Admin",
    )

    with pytest.raises(ProvisioningError, match="DATABASE_ADMIN_URL is required"):
        await provision_with_settings(local_settings(), spec)


def test_main_success_prints_result_without_secrets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = build_provisioning_spec(
        organization_name="Acme GmbH",
        organization_slug="acme",
        admin_email="admin@acme.test",
        admin_subject="oidc|admin-1",
        admin_display_name="Acme Admin",
    )
    result = ProvisioningResult(
        organization_id=uuid.uuid4(),
        organization_slug="acme",
        user_id=uuid.uuid4(),
        membership_id=uuid.uuid4(),
        admin_role_id=uuid.uuid4(),
        roles_created=3,
        permissions_granted=42,
    )

    async def fake_provision(settings: Settings, given_spec: object) -> ProvisioningResult:
        assert settings.database_admin_url == ADMIN_URL
        assert given_spec == spec
        return result

    monkeypatch.setattr(provision, "get_settings", lambda: local_settings(admin_url=ADMIN_URL))
    monkeypatch.setattr(provision, "provision_with_settings", fake_provision)

    exit_code = main(valid_args())

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Provisioned organization 'acme'" in captured.out
    assert str(result.organization_id) in captured.out
    assert "admin_pw" not in captured.out + captured.err


def test_main_refuses_missing_admin_url_without_connecting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(provision, "get_settings", lambda: local_settings())

    exit_code = main(valid_args())

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "DATABASE_ADMIN_URL is required" in captured.err


def test_main_rejects_invalid_arguments_before_loading_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    called = False

    def fake_get_settings() -> Settings:
        nonlocal called
        called = True
        return local_settings()

    monkeypatch.setattr(provision, "get_settings", fake_get_settings)
    args = valid_args()
    args[args.index("acme")] = "Bad Slug"

    exit_code = main(args)

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Organization slug" in captured.err
    assert called is False


def test_main_hides_invalid_configuration_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def invalid_settings() -> Settings:
        return Settings(
            _env_file=None,
            app_env=AppEnvironment.LOCAL,
            auth_mode=AuthMode.DISABLED,
            database_url="postgresql://grc_nexus:SUPERSECRET@db.test:5432/grc_nexus",
            log_level="WARNING",
        )

    monkeypatch.setattr(provision, "get_settings", invalid_settings)

    exit_code = main(valid_args())

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "invalid configuration" in captured.err
    assert "SUPERSECRET" not in captured.out + captured.err


def test_main_maps_database_errors_to_safe_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = build_provisioning_spec(
        organization_name="Acme GmbH",
        organization_slug="acme",
        admin_email="admin@acme.test",
        admin_subject="oidc|admin-1",
        admin_display_name="Acme Admin",
    )
    assert spec.organization_slug == "acme"

    async def failing_provision(settings: Settings, given_spec: object) -> ProvisioningResult:
        raise provision.SQLAlchemyError("connection refused for admin_pw")

    monkeypatch.setattr(provision, "get_settings", lambda: local_settings(admin_url=ADMIN_URL))
    monkeypatch.setattr(provision, "provision_with_settings", failing_provision)

    exit_code = main(valid_args())

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "database error (SQLAlchemyError)" in captured.err
    assert "admin_pw" not in captured.out + captured.err


def test_validation_error_is_handled_by_main(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken_validator() -> Settings:
        raise ValidationError.from_exception_data("Settings", [])

    monkeypatch.setattr(provision, "get_settings", broken_validator)

    exit_code = main(valid_args())

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "invalid configuration" in captured.err


def test_provisioned_auditor_and_member_match_seeded_default_grants() -> None:
    base = {name: {code.value for code in codes} for name, _, codes in DEFAULT_ROLE_DEFINITIONS}
    seeded: dict[str, set[str]] = {name: set(codes) for name, codes in base.items()}
    for grants in (
        PHASE2_ROLE_PERMISSION_GRANTS,
        PHASE3_ROLE_PERMISSION_GRANTS,
        PHASE4_ROLE_PERMISSION_GRANTS,
        PHASE4_DOCUMENT_ROLE_PERMISSION_GRANTS,
        PHASE5_ROLE_PERMISSION_GRANTS,
        PHASE6_ROLE_PERMISSION_GRANTS,
        PHASE8_ROLE_PERMISSION_GRANTS,
        PHASE9_ROLE_PERMISSION_GRANTS,
        PHASE10_ROLE_PERMISSION_GRANTS,
        PHASE11_ROLE_PERMISSION_GRANTS,
        PHASE12_ROLE_PERMISSION_GRANTS,
        PHASE13_ROLE_PERMISSION_GRANTS,
        PHASE15_ROLE_PERMISSION_GRANTS,
    ):
        for role_name, codes in grants.items():
            seeded.setdefault(role_name, set()).update(codes)

    for role_name in ("Auditor", "Member"):
        provisioned_grants = base[role_name] | set(_ADDITIONAL_ROLE_PERMISSIONS[role_name])
        assert provisioned_grants == seeded[role_name]
