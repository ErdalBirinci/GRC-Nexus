import pytest
from pydantic import ValidationError

from app.core.config import (
    LOCAL_DEMO_APP_DATABASE_URL,
    LOCAL_DEMO_DATABASE_URL,
    AppEnvironment,
    AuthMode,
    Settings,
    SmtpSecurity,
    StorageBackend,
)


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "database_url": "postgresql+asyncpg://grc_nexus:test_only_not_a_secret@db.test:5432/grc_nexus",
    }
    environment = overrides.get("app_env")
    if environment in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}:
        values["app_public_url"] = "https://app.example.test"
        values["smtp_security"] = SmtpSecurity.STARTTLS
        values["malware_scanner_backend"] = "clamav"
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_defaults_use_disabled_auth_and_local_environment() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_env is AppEnvironment.LOCAL
    assert settings.auth_mode is AuthMode.DISABLED
    assert settings.database_url == LOCAL_DEMO_DATABASE_URL


@pytest.mark.parametrize("environment", [AppEnvironment.LOCAL, AppEnvironment.TEST])
def test_dev_auth_is_allowed_in_local_and_test(environment: AppEnvironment) -> None:
    settings = make_settings(app_env=environment, auth_mode=AuthMode.DEV)

    assert settings.auth_mode is AuthMode.DEV


@pytest.mark.parametrize("environment", [AppEnvironment.STAGING, AppEnvironment.PRODUCTION])
def test_dev_auth_is_rejected_outside_local_and_test(environment: AppEnvironment) -> None:
    with pytest.raises(ValidationError, match="AUTH_MODE=dev"):
        make_settings(app_env=environment, auth_mode=AuthMode.DEV)


def test_env_vars_cannot_enable_dev_auth_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://grc_nexus:pw@db.test:5432/grc_nexus")

    with pytest.raises(ValidationError, match="AUTH_MODE=dev"):
        Settings(_env_file=None)


@pytest.mark.parametrize("environment", [AppEnvironment.STAGING, AppEnvironment.PRODUCTION])
def test_local_demo_database_is_rejected_outside_local_and_test(
    environment: AppEnvironment,
) -> None:
    with pytest.raises(ValidationError, match="local demo database"):
        make_settings(app_env=environment, database_url=LOCAL_DEMO_DATABASE_URL)


def test_non_postgres_database_url_is_rejected() -> None:
    with pytest.raises(ValidationError, match=r"postgresql\+asyncpg"):
        make_settings(database_url="sqlite+aiosqlite:///./test.db")


def test_database_admin_url_must_use_asyncpg() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        make_settings(database_admin_url="postgresql://grc_nexus:pw@db.test:5432/grc_nexus")


def test_migration_url_prefers_admin_url() -> None:
    admin = "postgresql+asyncpg://grc_nexus_owner:pw@db.test:5432/grc_nexus"
    settings = make_settings(database_admin_url=admin)

    assert settings.migration_database_url == admin
    assert make_settings().migration_database_url == make_settings().database_url


def test_database_url_and_admin_url_must_use_different_roles() -> None:
    with pytest.raises(ValidationError, match="different database roles"):
        make_settings(
            database_admin_url=(
                "postgresql+asyncpg://grc_nexus:other_pw@other-host.test:5432/grc_nexus"
            )
        )
    with pytest.raises(ValidationError, match="different database roles"):
        make_settings(
            database_admin_url=(
                "postgresql+asyncpg://gr%63_nexus:other_pw@other-host.test:5432/grc_nexus"
            )
        )


@pytest.mark.parametrize("environment", [AppEnvironment.STAGING, AppEnvironment.PRODUCTION])
def test_local_demo_application_url_is_rejected_outside_local_and_test(
    environment: AppEnvironment,
) -> None:
    with pytest.raises(ValidationError, match="local demo database"):
        make_settings(app_env=environment, database_url=LOCAL_DEMO_APP_DATABASE_URL)


def test_validation_errors_do_not_expose_database_passwords() -> None:
    secret = "SUPERSECRET-DB-PASSWORD"
    with pytest.raises(ValidationError) as exc_info:
        make_settings(database_url=f"postgresql://grc_nexus:{secret}@db.test:5432/grc_nexus")

    assert secret not in str(exc_info.value)
    assert secret not in repr(exc_info.value)


def test_wildcard_cors_origin_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Wildcard CORS"):
        make_settings(cors_origins="*")


@pytest.mark.parametrize(
    "origin",
    [
        "allowed.example",
        "ftp://allowed.example",
        "https://allowed.example/path",
        "https://user:origin-secret@allowed.example",
        "http://allowed.example:not-a-port",
        "http://allowed example",
    ],
)
def test_invalid_cors_origin_is_rejected(origin: str) -> None:
    with pytest.raises(ValidationError, match="Invalid CORS origin"):
        make_settings(cors_origins=origin)


def test_cors_origins_are_normalized() -> None:
    settings = make_settings(
        cors_origins=" http://localhost:5173/ , https://app.example.test , http://127.0.0.1:5173 "
    )

    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "https://app.example.test",
        "http://127.0.0.1:5173",
    ]


def test_log_level_is_normalized() -> None:
    settings = make_settings(log_level="info")

    assert settings.log_level == "INFO"


def test_hsts_is_only_enabled_for_staging_and_production() -> None:
    assert make_settings(app_env=AppEnvironment.LOCAL).is_hsts_enabled is False
    assert make_settings(app_env=AppEnvironment.TEST).is_hsts_enabled is False
    assert make_settings(app_env=AppEnvironment.STAGING).is_hsts_enabled is True
    assert make_settings(app_env=AppEnvironment.PRODUCTION).is_hsts_enabled is True


def oidc_values(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "app_env": AppEnvironment.TEST,
        "auth_mode": AuthMode.OIDC,
        "oidc_issuer_url": "https://idp.example.test",
        "oidc_client_id": "test-client",
        "oidc_client_secret": "synthetic-client-secret",
        "oidc_redirect_uri": "http://testserver/api/v1/auth/callback",
    }
    values.update(overrides)
    return values


def test_oidc_mode_requires_full_configuration() -> None:
    with pytest.raises(ValidationError, match="AUTH_MODE=oidc requires"):
        make_settings(auth_mode=AuthMode.OIDC)

    for missing in ("oidc_issuer_url", "oidc_client_id", "oidc_client_secret", "oidc_redirect_uri"):
        values = oidc_values()
        values[missing] = None
        with pytest.raises(ValidationError, match="AUTH_MODE=oidc requires"):
            make_settings(**values)


def test_oidc_configuration_is_valid_in_local_and_test() -> None:
    for environment in (AppEnvironment.LOCAL, AppEnvironment.TEST):
        settings = make_settings(**oidc_values(app_env=environment))

        assert settings.auth_mode is AuthMode.OIDC
        assert settings.session_cookie_secure is False
        assert settings.session_idle_timeout_seconds < settings.session_absolute_timeout_seconds


def test_oidc_production_configuration_requires_https_and_secure_cookie() -> None:
    production = oidc_values(
        app_env=AppEnvironment.PRODUCTION,
        oidc_issuer_url="http://idp.example.test",
        oidc_redirect_uri="https://app.example.test/api/v1/auth/callback",
        session_cookie_secure=True,
    )
    with pytest.raises(ValidationError, match="OIDC_ISSUER_URL must use https"):
        make_settings(**production)

    production = oidc_values(
        app_env=AppEnvironment.PRODUCTION,
        oidc_redirect_uri="http://app.example.test/api/v1/auth/callback",
        session_cookie_secure=True,
    )
    with pytest.raises(ValidationError, match="OIDC_REDIRECT_URI must use https"):
        make_settings(**production)

    production = oidc_values(
        app_env=AppEnvironment.PRODUCTION,
        oidc_redirect_uri="https://app.example.test/api/v1/auth/callback",
        session_cookie_secure=False,
    )
    with pytest.raises(ValidationError, match="SESSION_COOKIE_SECURE"):
        make_settings(**production)

    valid = make_settings(
        **oidc_values(
            app_env=AppEnvironment.PRODUCTION,
            oidc_redirect_uri="https://app.example.test/api/v1/auth/callback",
            session_cookie_secure=True,
        )
    )
    assert valid.auth_mode is AuthMode.OIDC
    assert "synthetic-client-secret" not in repr(valid)


@pytest.mark.parametrize(
    "overrides",
    [
        {"oidc_issuer_url": "ftp://idp.example.test"},
        {"oidc_issuer_url": "https://user:secret@idp.example.test"},
        {"oidc_redirect_uri": "https://app.example.test/callback?x=1"},
        {"oidc_redirect_uri": "not-a-url"},
        {"oidc_scopes": "profile email"},
        {"oidc_post_login_redirect": "https://evil.example.test"},
        {"oidc_post_logout_redirect": "//evil.example.test"},
        {"session_cookie_name": "bad cookie"},
        {
            "session_idle_timeout_seconds": 300,
            "session_absolute_timeout_seconds": 200,
        },
    ],
)
def test_invalid_oidc_and_session_settings_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_settings(**oidc_values(**overrides))


def test_oidc_secret_is_not_exposed_in_validation_errors() -> None:
    secret = "SYNTHETIC-SECRET-MUST-NOT-LEAK"
    with pytest.raises(ValidationError) as exc_info:
        make_settings(
            **oidc_values(
                oidc_client_secret=secret,
                oidc_redirect_uri="https://app.example.test/callback?x=1",
            )
        )

    assert secret not in str(exc_info.value)
    assert secret not in repr(exc_info.value)


def test_email_settings_defaults_are_local_mailpit_friendly() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_public_url == "http://127.0.0.1:8080"
    assert settings.email_from == "GRC Nexus <no-reply@grc-nexus.test>"
    assert settings.smtp_host == "127.0.0.1"
    assert settings.smtp_port == 1025
    assert settings.smtp_security is SmtpSecurity.NONE


def test_production_email_configuration_requires_https_and_secure_smtp() -> None:
    with pytest.raises(ValidationError, match="APP_PUBLIC_URL must use https"):
        make_settings(
            app_env=AppEnvironment.PRODUCTION,
            app_public_url="http://app.example.test",
            smtp_security=SmtpSecurity.STARTTLS,
        )
    with pytest.raises(ValidationError, match="SMTP_SECURITY must use starttls or ssl"):
        make_settings(
            app_env=AppEnvironment.PRODUCTION,
            app_public_url="https://app.example.test",
            smtp_security=SmtpSecurity.NONE,
        )
    valid = make_settings(
        app_env=AppEnvironment.PRODUCTION,
        app_public_url="https://app.example.test/",
        smtp_security=SmtpSecurity.SSL,
    )
    assert valid.app_public_url == "https://app.example.test"


@pytest.mark.parametrize(
    "overrides",
    [
        {"app_public_url": "ftp://app.example.test"},
        {"app_public_url": "https://app.example.test/path?x=1"},
        {"app_public_url": "https://user:secret@app.example.test"},
        {"email_from": "GRC Nexus <not-an-email>"},
        {"email_from": "GRC Nexus <no-reply@grc-nexus.test>\r\nBcc: other@example.test"},
        {"email_from": ("GRC Nexus <no-reply@grc-nexus.test>, other@example.test")},
        {"smtp_host": "smtp host"},
        {"smtp_username": "mailer"},
        {"smtp_password": "only-password"},
    ],
)
def test_invalid_email_settings_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_settings(**overrides)


def test_bounce_webhook_secret_validation() -> None:
    settings = Settings(_env_file=None)
    assert settings.bounce_webhook_secret is None
    assert make_settings(bounce_webhook_secret="   ").bounce_webhook_secret is None
    with pytest.raises(ValidationError, match="BOUNCE_WEBHOOK_SECRET"):
        make_settings(bounce_webhook_secret="too-short")
    valid = make_settings(bounce_webhook_secret="  synthetic-bounce-secret  ")
    assert valid.bounce_webhook_secret is not None
    assert valid.bounce_webhook_secret.get_secret_value() == "synthetic-bounce-secret"
    assert "synthetic-bounce-secret" not in repr(valid)


def test_email_worker_settings_defaults_and_validation() -> None:
    settings = Settings(_env_file=None)
    assert settings.email_worker_enabled is True
    assert settings.email_worker_max_attempts == 5
    assert settings.email_worker_poll_interval_seconds == 1.0
    assert settings.email_worker_lease_seconds > settings.smtp_timeout_seconds
    assert settings.invitation_email_rate_limit_max_sends == 5
    assert settings.invitation_email_rate_limit_window_seconds == 3600
    assert settings.invitation_resend_cooldown_seconds == 60

    with pytest.raises(ValidationError):
        Settings(_env_file=None, invitation_email_rate_limit_max_sends=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, invitation_resend_cooldown_seconds=0)

    with pytest.raises(ValidationError, match="EMAIL_WORKER_RETRY_MAX_SECONDS"):
        Settings(
            _env_file=None,
            email_worker_retry_base_seconds=100,
            email_worker_retry_max_seconds=50,
        )
    with pytest.raises(ValidationError, match="EMAIL_WORKER_LEASE_SECONDS"):
        Settings(
            _env_file=None,
            smtp_timeout_seconds=10,
            email_worker_lease_seconds=10,
        )


def test_smtp_password_is_not_exposed_in_validation_errors() -> None:
    secret = "SYNTHETIC-SMTP-PASSWORD-MUST-NOT-LEAK"
    with pytest.raises(ValidationError) as exc_info:
        make_settings(
            smtp_username="mailer",
            smtp_password=secret,
            email_from="GRC Nexus <not-an-email>",
        )

    assert secret not in str(exc_info.value)
    assert secret not in repr(exc_info.value)


def s3_values(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "evidence_storage_backend": StorageBackend.S3,
        "evidence_s3_endpoint_url": "http://minio.test:9000/",
        "evidence_s3_bucket": "grc-nexus-evidence",
        "evidence_s3_access_key": "synthetic-minio-access-key",
        "evidence_s3_secret_key": "synthetic-minio-secret-key",
    }
    values.update(overrides)
    return values


def test_storage_defaults_to_local_adapter() -> None:
    settings = Settings(_env_file=None)

    assert settings.evidence_storage_backend is StorageBackend.LOCAL
    assert settings.evidence_storage_path == ".data/evidence"


def test_s3_storage_settings_are_normalized_and_secret_is_hidden() -> None:
    settings = make_settings(**s3_values())

    assert settings.evidence_storage_backend is StorageBackend.S3
    assert settings.evidence_s3_endpoint_url == "http://minio.test:9000"
    assert settings.evidence_s3_bucket == "grc-nexus-evidence"
    assert "synthetic-minio-secret-key" not in repr(settings)


def test_s3_storage_requires_complete_settings() -> None:
    for missing in (
        "evidence_s3_endpoint_url",
        "evidence_s3_bucket",
        "evidence_s3_access_key",
        "evidence_s3_secret_key",
    ):
        values = s3_values()
        values[missing] = None
        with pytest.raises(ValidationError, match="EVIDENCE_STORAGE_BACKEND=s3 requires"):
            make_settings(**values)


def test_s3_storage_production_requires_https_endpoint() -> None:
    with pytest.raises(ValidationError, match="EVIDENCE_S3_ENDPOINT_URL must use https"):
        make_settings(
            app_env=AppEnvironment.PRODUCTION,
            **s3_values(evidence_s3_endpoint_url="http://minio.test:9000"),
        )
    valid = make_settings(
        app_env=AppEnvironment.PRODUCTION,
        **s3_values(evidence_s3_endpoint_url="https://s3.example.test"),
    )
    assert valid.evidence_storage_backend is StorageBackend.S3


def test_invalid_s3_storage_settings_are_rejected() -> None:
    for overrides in (
        {"evidence_s3_endpoint_url": "http://minio.test:9000/prefix"},
        {"evidence_s3_endpoint_url": "ftp://minio.test"},
        {"evidence_s3_bucket": "Not A Bucket"},
        {"evidence_s3_region": "US EAST"},
    ):
        with pytest.raises(ValidationError):
            make_settings(**s3_values(**overrides))
