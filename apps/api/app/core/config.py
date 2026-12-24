"""Application settings with validation for safe defaults."""

import re
from enum import StrEnum
from functools import lru_cache
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__

LOCAL_DEMO_DATABASE_URL = (
    "postgresql+asyncpg://grc_nexus:local_demo_only_change_me@127.0.0.1:5432/grc_nexus"
)
LOCAL_DEMO_APP_DATABASE_URL = (
    "postgresql+asyncpg://grc_nexus_app:local_demo_app_only_change_me@127.0.0.1:5432/grc_nexus"
)
_LOCAL_DEMO_DATABASE_URLS = frozenset({LOCAL_DEMO_DATABASE_URL, LOCAL_DEMO_APP_DATABASE_URL})
_COOKIE_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")


class AppEnvironment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class AuthMode(StrEnum):
    DISABLED = "disabled"
    DEV = "dev"
    OIDC = "oidc"


def _validate_absolute_url(value: str, field: str, *, allow_query: bool = False) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or (not allow_query and parsed.query)
    ):
        raise ValueError(
            f"{field} must be an absolute http(s) URL without credentials or fragment."
        )
    return value


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or a .env file."""

    model_config = SettingsConfigDict(
        env_file=("../../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    app_name: str = "GRC Nexus API"
    app_version: str = __version__
    app_env: AppEnvironment = AppEnvironment.LOCAL
    auth_mode: AuthMode = AuthMode.DISABLED
    database_url: str = LOCAL_DEMO_DATABASE_URL
    database_admin_url: str | None = None
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    api_docs_enabled: bool = True
    database_health_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=5, ge=0, le=50)
    database_pool_timeout_seconds: float = Field(default=10.0, gt=0, le=60)

    oidc_issuer_url: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: SecretStr | None = None
    oidc_redirect_uri: str | None = None
    oidc_scopes: str = "openid profile email"
    oidc_post_login_redirect: str = "/"
    oidc_post_logout_redirect: str = "/"
    oidc_http_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    oidc_jwks_cache_seconds: int = Field(default=300, ge=0, le=3600)
    oidc_clock_skew_seconds: int = Field(default=30, ge=0, le=300)
    oidc_transaction_ttl_seconds: int = Field(default=300, gt=0, le=1800)
    invitation_token_ttl_seconds: int = Field(default=604800, gt=0, le=2592000)

    session_cookie_name: str = "grc_session"
    session_transaction_cookie_name: str = "grc_oidc_tx"
    session_cookie_secure: bool = False
    session_idle_timeout_seconds: int = Field(default=1800, gt=0, le=86400)
    session_absolute_timeout_seconds: int = Field(default=28800, gt=0, le=604800)

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.upper()
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg:// scheme.")
        return value

    @field_validator("database_admin_url")
    @classmethod
    def validate_database_admin_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_ADMIN_URL must use the postgresql+asyncpg:// scheme.")
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if not origins:
            raise ValueError("CORS_ORIGINS must include at least one explicit origin.")

        normalized: list[str] = []
        for origin in origins:
            if "*" in origin:
                raise ValueError("Wildcard CORS origins are not allowed.")
            if any(character.isspace() for character in origin):
                raise ValueError("Invalid CORS origin.")
            try:
                parsed = urlsplit(origin)
                _ = parsed.port
            except ValueError as exc:
                raise ValueError("Invalid CORS origin.") from exc
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.hostname is None
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("Invalid CORS origin.")
            normalized.append(f"{parsed.scheme}://{parsed.netloc}")
        return ",".join(normalized)

    @field_validator("oidc_issuer_url")
    @classmethod
    def validate_oidc_issuer_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().rstrip("/")
        return _validate_absolute_url(normalized, "OIDC_ISSUER_URL")

    @field_validator("oidc_client_id")
    @classmethod
    def validate_oidc_client_id(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip()

    @field_validator("oidc_client_secret")
    @classmethod
    def validate_oidc_client_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        return value

    @field_validator("oidc_redirect_uri")
    @classmethod
    def validate_oidc_redirect_uri(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip()
        validated = _validate_absolute_url(normalized, "OIDC_REDIRECT_URI")
        if not urlsplit(validated).path:
            raise ValueError("OIDC_REDIRECT_URI must include a path.")
        return validated

    @field_validator("oidc_scopes")
    @classmethod
    def validate_oidc_scopes(cls, value: str) -> str:
        scopes = list(dict.fromkeys(value.split()))
        if not scopes or "openid" not in scopes:
            raise ValueError("OIDC_SCOPES must include 'openid'.")
        if any(any(ord(character) < 33 or ord(character) > 126 for character in s) for s in scopes):
            raise ValueError("OIDC_SCOPES contains an invalid scope value.")
        return " ".join(scopes)

    @field_validator("oidc_post_login_redirect", "oidc_post_logout_redirect")
    @classmethod
    def validate_relative_redirect(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized.startswith("/")
            or normalized.startswith("//")
            or "\\" in normalized
            or any(ord(character) < 32 for character in normalized)
        ):
            raise ValueError("Redirect paths must be relative paths starting with a single '/'.")
        return normalized

    @field_validator("session_cookie_name", "session_transaction_cookie_name")
    @classmethod
    def validate_cookie_name(cls, value: str) -> str:
        if not _COOKIE_NAME_PATTERN.fullmatch(value):
            raise ValueError("Session cookie names must be short ASCII tokens.")
        return value

    @model_validator(mode="after")
    def validate_environment_safety(self) -> "Settings":
        if self.auth_mode is AuthMode.DEV and self.app_env not in {
            AppEnvironment.LOCAL,
            AppEnvironment.TEST,
        }:
            raise ValueError("AUTH_MODE=dev is allowed only in local or test environments.")

        if self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION} and (
            self.database_url in _LOCAL_DEMO_DATABASE_URLS
            or self.database_admin_url in _LOCAL_DEMO_DATABASE_URLS
        ):
            raise ValueError(
                "Database URLs must not use the local demo database outside local/test."
            )

        if self.database_admin_url is not None:
            app_role = unquote(urlsplit(self.database_url).username or "")
            admin_role = unquote(urlsplit(self.database_admin_url).username or "")
            if app_role == admin_role:
                raise ValueError(
                    "DATABASE_URL and DATABASE_ADMIN_URL must use different database roles."
                )

        if self.session_absolute_timeout_seconds < self.session_idle_timeout_seconds:
            raise ValueError(
                "SESSION_ABSOLUTE_TIMEOUT_SECONDS must be greater than or equal to "
                "SESSION_IDLE_TIMEOUT_SECONDS."
            )

        if self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}:
            if (
                self.oidc_issuer_url is not None
                and urlsplit(self.oidc_issuer_url).scheme != "https"
            ):
                raise ValueError("OIDC_ISSUER_URL must use https outside local/test.")
            if (
                self.oidc_redirect_uri is not None
                and urlsplit(self.oidc_redirect_uri).scheme != "https"
            ):
                raise ValueError("OIDC_REDIRECT_URI must use https outside local/test.")

        if self.auth_mode is AuthMode.OIDC:
            if (
                self.oidc_issuer_url is None
                or self.oidc_client_id is None
                or self.oidc_client_secret is None
                or self.oidc_redirect_uri is None
            ):
                raise ValueError(
                    "AUTH_MODE=oidc requires OIDC_ISSUER_URL, OIDC_CLIENT_ID, "
                    "OIDC_CLIENT_SECRET and OIDC_REDIRECT_URI."
                )
            if (
                self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}
                and not self.session_cookie_secure
            ):
                raise ValueError(
                    "SESSION_COOKIE_SECURE must be true when AUTH_MODE=oidc outside local/test."
                )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin for origin in self.cors_origins.split(",") if origin]

    @property
    def migration_database_url(self) -> str:
        return self.database_admin_url or self.database_url

    @property
    def is_hsts_enabled(self) -> bool:
        return self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}


@lru_cache
def get_settings() -> Settings:
    return Settings()
