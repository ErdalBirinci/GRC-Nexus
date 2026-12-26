"""Application settings with validation for safe defaults."""

import base64
import binascii
import re
from email.utils import getaddresses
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
_SENDER_ADDRESS_PATTERN = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


class AppEnvironment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class AuthMode(StrEnum):
    DISABLED = "disabled"
    DEV = "dev"
    OIDC = "oidc"


class SmtpSecurity(StrEnum):
    NONE = "none"
    STARTTLS = "starttls"
    SSL = "ssl"


class StorageBackend(StrEnum):
    LOCAL = "local"
    S3 = "s3"


class MalwareScannerBackend(StrEnum):
    NOOP = "noop"
    CLAMAV = "clamav"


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

    app_public_url: str = "http://127.0.0.1:8080"
    email_from: str = "GRC Nexus <no-reply@grc-nexus.test>"
    smtp_host: str = "127.0.0.1"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_security: SmtpSecurity = SmtpSecurity.NONE
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    email_worker_enabled: bool = True
    email_worker_poll_interval_seconds: float = Field(default=1.0, gt=0, le=60)
    email_worker_max_attempts: int = Field(default=5, ge=1, le=20)
    email_worker_retry_base_seconds: float = Field(default=30.0, gt=0, le=3600)
    email_worker_retry_max_seconds: float = Field(default=3600.0, gt=0, le=86400)
    email_worker_lease_seconds: float = Field(default=120.0, gt=0, le=3600)
    invitation_email_rate_limit_max_sends: int = Field(default=5, ge=1, le=100)
    invitation_email_rate_limit_window_seconds: int = Field(default=3600, ge=60, le=86400)
    invitation_resend_cooldown_seconds: int = Field(default=60, ge=1, le=3600)
    invitation_reminders_enabled: bool = True
    invitation_reminder_lead_seconds: int = Field(default=86400, ge=60, le=2592000)
    bounce_webhook_secret: SecretStr | None = None
    bounce_webhook_signing_secret: SecretStr | None = None
    bounce_webhook_timestamp_tolerance_seconds: int = Field(default=300, ge=30, le=3600)
    bounce_inbox_host: str | None = None
    bounce_inbox_port: int = Field(default=993, ge=1, le=65535)
    bounce_inbox_username: str | None = None
    bounce_inbox_password: SecretStr | None = None
    bounce_inbox_mailbox: str = "INBOX"
    bounce_inbox_poll_interval_seconds: float = Field(default=30.0, gt=0, le=3600)
    email_data_retention_days: int = Field(default=90, ge=1, le=3650)
    email_cleanup_interval_seconds: float = Field(default=3600.0, ge=1, le=86400)
    ops_alert_bounce_rate: float = Field(default=0.2, ge=0, le=1)
    ops_alert_min_samples: int = Field(default=5, ge=1, le=10000)
    ops_alert_failed_threshold: int = Field(default=5, ge=1, le=10000)
    ops_alert_stuck_seconds: int = Field(default=600, ge=60, le=86400)
    evidence_storage_backend: StorageBackend = StorageBackend.LOCAL
    evidence_storage_path: str = ".data/evidence"
    evidence_s3_endpoint_url: str | None = None
    evidence_s3_bucket: str | None = None
    evidence_s3_access_key: str | None = None
    evidence_s3_secret_key: SecretStr | None = None
    evidence_s3_region: str = "us-east-1"
    evidence_s3_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    evidence_max_upload_bytes: int = Field(default=5_242_880, ge=1024, le=20_000_000)
    malware_scanner_backend: MalwareScannerBackend = MalwareScannerBackend.NOOP
    clamav_host: str = "127.0.0.1"
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    clamav_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    auth_rate_limit_enabled: bool = True
    auth_rate_limit_max_requests: int = Field(default=60, ge=1, le=10_000)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1, le=86_400)
    audit_shipping_enabled: bool = False
    audit_shipper_enabled: bool = False
    audit_shipper_url: str | None = None
    audit_shipper_token: SecretStr | None = None
    audit_shipper_file_path: str = "./var/audit-outbox.jsonl"
    audit_shipper_batch_size: int = Field(default=100, ge=1, le=1000)
    audit_shipper_lease_seconds: int = Field(default=60, ge=10, le=3600)
    audit_shipper_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    worker_poll_interval_seconds: float = Field(default=5.0, gt=0, le=300)
    worker_batch_size: int = Field(default=20, ge=1, le=200)
    job_max_attempts: int = Field(default=5, ge=1, le=20)
    integration_encryption_key: SecretStr | None = None
    integration_encryption_keys: SecretStr | None = None
    integration_active_key_id: str = "v1"
    integration_allowed_hosts: str = ""
    integration_http_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    integration_max_response_bytes: int = Field(default=1_000_000, ge=1024, le=10_000_000)
    integration_max_pages: int = Field(default=10, ge=1, le=100)
    integration_max_records: int = Field(default=1000, ge=1, le=100_000)
    integration_rate_limit_per_minute: int = Field(default=60, ge=0, le=10_000)
    integration_max_retry_after_seconds: float = Field(default=5.0, ge=0, le=60)
    integration_oauth_state_ttl_seconds: int = Field(default=600, ge=60, le=1800)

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

    @field_validator("app_public_url")
    @classmethod
    def validate_app_public_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        _validate_absolute_url(normalized, "APP_PUBLIC_URL")
        return normalized

    @field_validator("email_from")
    @classmethod
    def validate_email_from(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or len(normalized) > 320
            or any(ord(character) < 32 or ord(character) == 127 for character in normalized)
        ):
            raise ValueError("EMAIL_FROM must be a single-line sender address.")
        addresses = getaddresses([normalized])
        if len(addresses) != 1 or not _SENDER_ADDRESS_PATTERN.fullmatch(addresses[0][1]):
            raise ValueError("EMAIL_FROM must contain one valid email address.")
        return normalized

    @field_validator("smtp_host")
    @classmethod
    def validate_smtp_host(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or len(normalized) > 253
            or any(character.isspace() or ord(character) < 32 for character in normalized)
        ):
            raise ValueError("SMTP_HOST must be a non-empty hostname.")
        return normalized

    @field_validator("smtp_username")
    @classmethod
    def validate_smtp_username(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip()
        if len(normalized) > 320 or any(
            ord(character) < 32 or ord(character) == 127 for character in normalized
        ):
            raise ValueError("SMTP_USERNAME must be a single-line value.")
        return normalized

    @field_validator("smtp_password")
    @classmethod
    def validate_smtp_password(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value():
            return None
        return value

    @field_validator("bounce_webhook_secret")
    @classmethod
    def validate_bounce_webhook_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        secret = value.get_secret_value().strip()
        if not secret:
            return None
        if len(secret) < 16:
            raise ValueError("BOUNCE_WEBHOOK_SECRET must be at least 16 characters.")
        return SecretStr(secret)

    @field_validator("bounce_webhook_signing_secret")
    @classmethod
    def validate_bounce_signing_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        secret = value.get_secret_value().strip()
        if not secret:
            return None
        if len(secret) < 32:
            raise ValueError("BOUNCE_WEBHOOK_SIGNING_SECRET must be at least 32 characters.")
        return SecretStr(secret)

    @field_validator("bounce_inbox_host")
    @classmethod
    def validate_bounce_inbox_host(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip()
        if len(normalized) > 253 or any(
            character.isspace() or ord(character) < 32 for character in normalized
        ):
            raise ValueError("BOUNCE_INBOX_HOST must be a non-empty hostname.")
        return normalized

    @field_validator("bounce_inbox_username")
    @classmethod
    def validate_bounce_inbox_username(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip()
        if len(normalized) > 320 or any(
            ord(character) < 32 or ord(character) == 127 for character in normalized
        ):
            raise ValueError("BOUNCE_INBOX_USERNAME must be a single-line value.")
        return normalized

    @field_validator("bounce_inbox_password")
    @classmethod
    def validate_bounce_inbox_password(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value():
            return None
        return value

    @field_validator("evidence_s3_endpoint_url")
    @classmethod
    def validate_evidence_s3_endpoint_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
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
            raise ValueError(
                "EVIDENCE_S3_ENDPOINT_URL must be an http(s) URL without path, "
                "query, credentials or fragment."
            )
        return normalized

    @field_validator("evidence_s3_bucket")
    @classmethod
    def validate_evidence_s3_bucket(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", normalized):
            raise ValueError(
                "EVIDENCE_S3_BUCKET must be 3-63 lowercase letters, digits or hyphens."
            )
        return normalized

    @field_validator("evidence_s3_access_key")
    @classmethod
    def validate_evidence_s3_access_key(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip()
        if len(normalized) > 200 or any(ord(character) < 33 for character in normalized):
            raise ValueError("EVIDENCE_S3_ACCESS_KEY must be a single line value.")
        return normalized

    @field_validator("evidence_s3_secret_key")
    @classmethod
    def validate_evidence_s3_secret_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        return SecretStr(value.get_secret_value().strip())

    @field_validator("integration_encryption_key")
    @classmethod
    def validate_integration_encryption_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        raw = value.get_secret_value().strip()
        try:
            decoded = base64.b64decode(raw, validate=True)
        except (ValueError, binascii.Error):
            raise ValueError(
                "INTEGRATION_ENCRYPTION_KEY must be base64-encoded 32 bytes."
            ) from None
        if len(decoded) != 32:
            raise ValueError("INTEGRATION_ENCRYPTION_KEY must be base64-encoded 32 bytes.")
        return SecretStr(raw)

    @field_validator("integration_allowed_hosts")
    @classmethod
    def validate_integration_allowed_hosts(cls, value: str) -> str:
        hosts = [host.strip().lower().rstrip(".") for host in value.split(",") if host.strip()]
        for host in hosts:
            labels = host.split(".")
            if (
                not host
                or len(host) > 253
                or host == "localhost"
                or host.endswith(".localhost")
                or re.fullmatch(r"[0-9.]+", host)
                or any(
                    not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in labels
                )
            ):
                raise ValueError("INTEGRATION_ALLOWED_HOSTS must be comma-separated hostnames.")
        return ",".join(dict.fromkeys(hosts))

    @field_validator("evidence_s3_region")
    @classmethod
    def validate_evidence_s3_region(cls, value: str) -> str:
        normalized = value.strip()
        if not re.fullmatch(r"[a-z0-9-]{1,32}", normalized):
            raise ValueError("EVIDENCE_S3_REGION is not valid.")
        return normalized

    @field_validator("clamav_host")
    @classmethod
    def validate_clamav_host(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or len(normalized) > 253
            or any(character.isspace() or ord(character) < 32 for character in normalized)
        ):
            raise ValueError("CLAMAV_HOST must be a non-empty hostname.")
        return normalized

    @field_validator("bounce_inbox_mailbox")
    @classmethod
    def validate_bounce_inbox_mailbox(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or len(normalized) > 200
            or any(
                character in {'"', "\\", "\r", "\n"} or ord(character) < 32
                for character in normalized
            )
        ):
            raise ValueError("BOUNCE_INBOX_MAILBOX contains invalid characters.")
        return normalized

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

        if self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}:
            if urlsplit(self.app_public_url).scheme != "https":
                raise ValueError("APP_PUBLIC_URL must use https outside local/test.")
            if self.smtp_security is SmtpSecurity.NONE:
                raise ValueError("SMTP_SECURITY must use starttls or ssl outside local/test.")

        if self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}:
            if not self.auth_rate_limit_enabled:
                raise ValueError("AUTH_RATE_LIMIT_ENABLED must be true outside local/test.")
            if self.malware_scanner_backend is MalwareScannerBackend.NOOP:
                raise ValueError(
                    "MALWARE_SCANNER_BACKEND=noop is allowed only in local or test environments."
                )

        if self.email_worker_retry_max_seconds < self.email_worker_retry_base_seconds:
            raise ValueError(
                "EMAIL_WORKER_RETRY_MAX_SECONDS must be greater than or equal to "
                "EMAIL_WORKER_RETRY_BASE_SECONDS."
            )
        if self.email_worker_lease_seconds <= self.smtp_timeout_seconds:
            raise ValueError(
                "EMAIL_WORKER_LEASE_SECONDS must be greater than SMTP_TIMEOUT_SECONDS."
            )

        if self.smtp_username is not None and self.smtp_password is None:
            raise ValueError("SMTP_PASSWORD is required when SMTP_USERNAME is set.")
        if self.smtp_password is not None and self.smtp_username is None:
            raise ValueError("SMTP_USERNAME is required when SMTP_PASSWORD is set.")

        if self.bounce_inbox_host is not None and (
            self.bounce_inbox_username is None or self.bounce_inbox_password is None
        ):
            raise ValueError(
                "BOUNCE_INBOX_USERNAME and BOUNCE_INBOX_PASSWORD are required "
                "when BOUNCE_INBOX_HOST is set."
            )
        if self.bounce_inbox_username is not None and self.bounce_inbox_host is None:
            raise ValueError("BOUNCE_INBOX_HOST is required when BOUNCE_INBOX_USERNAME is set.")

        if self.database_admin_url is not None:
            app_role = unquote(urlsplit(self.database_url).username or "")
            admin_role = unquote(urlsplit(self.database_admin_url).username or "")
            if app_role == admin_role:
                raise ValueError(
                    "DATABASE_URL and DATABASE_ADMIN_URL must use different database roles."
                )

        if self.evidence_storage_backend is StorageBackend.S3:
            if (
                self.evidence_s3_endpoint_url is None
                or self.evidence_s3_bucket is None
                or self.evidence_s3_access_key is None
                or self.evidence_s3_secret_key is None
            ):
                raise ValueError(
                    "EVIDENCE_STORAGE_BACKEND=s3 requires EVIDENCE_S3_ENDPOINT_URL, "
                    "EVIDENCE_S3_BUCKET, EVIDENCE_S3_ACCESS_KEY and EVIDENCE_S3_SECRET_KEY."
                )
            if (
                self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}
                and self.evidence_s3_endpoint_url is not None
                and urlsplit(self.evidence_s3_endpoint_url).scheme != "https"
            ):
                raise ValueError("EVIDENCE_S3_ENDPOINT_URL must use https outside local/test.")

        if (
            self.integration_encryption_keys is not None
            and self.integration_encryption_keys.get_secret_value().strip()
        ):
            from app.core import secret_box

            try:
                secret_box.load_keyring(
                    self.integration_encryption_keys,
                    self.integration_encryption_key,
                    self.integration_active_key_id,
                )
            except secret_box.SecretBoxError as exc:
                raise ValueError(f"INTEGRATION_ENCRYPTION_KEYS is invalid: {exc}") from None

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
    def integration_allowed_host_set(self) -> frozenset[str]:
        return frozenset(host for host in self.integration_allowed_hosts.split(",") if host)

    @property
    def integration_oauth_callback_url(self) -> str:
        return f"{self.app_public_url}/api/v1/integrations/oauth/callback"

    @property
    def integration_oauth_post_redirect_url(self) -> str:
        return f"{self.app_public_url}/integrations"

    @property
    def migration_database_url(self) -> str:
        return self.database_admin_url or self.database_url

    @property
    def is_hsts_enabled(self) -> bool:
        return self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}


@lru_cache
def get_settings() -> Settings:
    return Settings()
