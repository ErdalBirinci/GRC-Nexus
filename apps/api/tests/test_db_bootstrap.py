import pytest

from app import db_bootstrap
from app.core.config import AppEnvironment, AuthMode, Settings
from app.db_bootstrap import ensure_app_role

APP_URL = "postgresql+asyncpg://grc_nexus_app:app_pw@db.test:5432/grc_nexus"
ADMIN_URL = "postgresql+asyncpg://grc_nexus_owner:admin_pw@db.test:5432/grc_nexus"


def test_bootstrap_cli_refuses_to_run_outside_local_and_test(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    production = Settings(
        _env_file=None,
        app_env=AppEnvironment.PRODUCTION,
        auth_mode=AuthMode.DISABLED,
        database_url=APP_URL,
        database_admin_url=ADMIN_URL,
        app_public_url="https://grc.example.test",
        smtp_security="starttls",
        malware_scanner_backend="clamav",
        log_level="WARNING",
    )
    monkeypatch.setattr(db_bootstrap, "get_settings", lambda: production)

    exit_code = db_bootstrap.main()

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "disabled outside local and test environments" in captured.err
    assert "app_pw" not in captured.err
    assert "admin_pw" not in captured.err


def test_bootstrap_cli_requires_admin_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    local = Settings(
        _env_file=None,
        app_env=AppEnvironment.LOCAL,
        auth_mode=AuthMode.DISABLED,
        database_url=APP_URL,
        log_level="WARNING",
    )
    monkeypatch.setattr(db_bootstrap, "get_settings", lambda: local)

    exit_code = db_bootstrap.main()

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "DATABASE_ADMIN_URL is required" in captured.err


@pytest.mark.asyncio
async def test_ensure_app_role_rejects_unsafe_urls_before_connecting() -> None:
    with pytest.raises(ValueError, match="must differ"):
        await ensure_app_role(APP_URL, APP_URL)
    with pytest.raises(ValueError, match="must contain a password"):
        await ensure_app_role(
            ADMIN_URL, "postgresql+asyncpg://grc_nexus_app@db.test:5432/grc_nexus"
        )
    with pytest.raises(ValueError, match="role name"):
        await ensure_app_role(ADMIN_URL, "postgresql+asyncpg://Bad-Role:pw@db.test:5432/grc_nexus")
    with pytest.raises(ValueError, match="same database"):
        await ensure_app_role(ADMIN_URL, "postgresql+asyncpg://grc_nexus_app:pw@db.test:5432/other")
    with pytest.raises(ValueError, match="same database"):
        await ensure_app_role("postgresql+asyncpg://grc_nexus_owner:pw@db.test:5432", APP_URL)
