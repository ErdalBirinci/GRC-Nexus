import pytest

from app import seed
from app.core.config import AppEnvironment, AuthMode, Settings


def test_seed_cli_refuses_to_run_outside_local_and_test(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    production = Settings(
        _env_file=None,
        app_env=AppEnvironment.PRODUCTION,
        auth_mode=AuthMode.DISABLED,
        database_url="postgresql+asyncpg://grc_nexus:test_only_not_a_secret@db.internal:5432/grc_nexus",
        app_public_url="https://grc.example.test",
        smtp_security="starttls",
        malware_scanner_backend="clamav",
        log_level="WARNING",
    )
    monkeypatch.setattr(seed, "get_settings", lambda: production)

    exit_code = seed.main()

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "disabled outside local and test environments" in captured.err
    assert "test_only_not_a_secret" not in captured.err


def test_seed_cli_hides_invalid_configuration_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_URL", "postgresql://grc_nexus:SUPERSECRET@db.test:5432/grc_nexus")
    monkeypatch.setattr(seed, "get_settings", lambda: Settings(_env_file=None))

    exit_code = seed.main()

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "invalid configuration" in captured.err
    assert "SUPERSECRET" not in captured.err + captured.out
