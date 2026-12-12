from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.sources import PydanticBaseSettingsSource
from sqlalchemy.engine import make_url

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DEV_STORAGE_SECRET = "dev-only-change-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    storage_secret: str = _DEV_STORAGE_SECRET
    environment: str = "development"
    app_base_url: str = Field(
        default="http://localhost:8000", validation_alias="APP_BASE_URL"
    )
    log_dir: str = "logs"
    log_level: str = "DEBUG"
    upload_dir: str = "data/uploads"
    static_asset_version: str = Field(
        default="", validation_alias="STATIC_ASSET_VERSION"
    )
    upload_max_image_bytes: int = Field(
        default=5 * 1024 * 1024, validation_alias="UPLOAD_MAX_IMAGE_BYTES"
    )
    upload_max_file_bytes: int = Field(
        default=20 * 1024 * 1024, validation_alias="UPLOAD_MAX_FILE_BYTES"
    )
    upload_max_files: int = Field(default=3, validation_alias="UPLOAD_MAX_FILES")

    uvicorn_host: str = "127.0.0.1"
    uvicorn_port: int = 8000
    uvicorn_workers: int = 1
    uvicorn_proxy_headers: bool = False
    uvicorn_forwarded_allow_ips: str = "127.0.0.1"

    session_max_age_seconds: int = 8 * 60 * 60
    session_absolute_max_seconds: int = 24 * 60 * 60
    security_csrf_enabled: bool = True
    security_csp_enabled: bool = True
    security_hsts_enabled: bool = False
    auth_login_rate_limit: str = "10/minute"
    auth_mfa_resend_rate_limit: str = "5/minute"
    auth_mfa_totp_rate_limit: str = "10/minute"
    mfa_enabled: bool = False
    mfa_ttl: str = "30d"
    mfa_totp_key: str = Field(default="", validation_alias="MFA_TOTP_KEY")
    mfa_totp_keys: str = Field(default="", validation_alias="MFA_TOTP_KEYS")
    mfa_totp_active_key: str = Field(default="", validation_alias="MFA_TOTP_ACTIVE_KEY")

    auth_forgot_password_rate_limit: str = "5/minute"
    auth_activate_rate_limit: str = "10/minute"
    auth_admin_user_create_rate_limit: str = "20/minute"
    password_min_len: int = Field(default=12, ge=1, validation_alias="PASSWORD_MIN_LEN")
    password_max_len: int = Field(
        default=72, ge=1, le=72, validation_alias="PASSWORD_MAX_LEN"
    )
    upload_rate_limit: str = "20/minute"
    demo_mutation_rate_limit: str = Field(
        default="30/hour", validation_alias="DEMO_MUTATION_RATE_LIMIT"
    )
    trusted_hosts: str = Field(
        default="localhost,127.0.0.1,pulsedeck.lan", validation_alias="ALLOWED_HOSTS"
    )

    admin_email: str = Field(default="", validation_alias="ADMIN_EMAIL")
    admin_password: str = Field(default="", validation_alias="ADMIN_PASSWORD")
    admin_first_name: str = Field(default="Admin", validation_alias="ADMIN_FIRST_NAME")
    admin_last_name: str = Field(
        default="PulseDeck", validation_alias="ADMIN_LAST_NAME"
    )

    smtp_server: str = ""
    smtp_port: int = 587
    smtp_use_ssl: bool = False
    smtp_use_starttls: bool = True
    smtp_user: str = ""
    smtp_pass: str = ""
    email_from: str = ""

    mail_min_interval_ms: int = Field(
        default=3000, validation_alias="MAIL_MIN_INTERVAL_MS"
    )
    mail_max_per_hour: int = Field(default=300, validation_alias="MAIL_MAX_PER_HOUR")
    mail_max_attempts: int = Field(default=5, validation_alias="MAIL_MAX_ATTEMPTS")
    mail_idle_ms: int = Field(default=1000, validation_alias="MAIL_IDLE_MS")
    mail_max_age_days: int = Field(default=7, validation_alias="MAIL_MAX_AGE_DAYS")

    auth_link_ttl_days: int = Field(default=7, validation_alias="AUTH_LINK_TTL_DAYS")
    email_confirm_ttl_minutes: int = Field(
        default=60, validation_alias="EMAIL_CONFIRM_TTL_MINUTES"
    )
    ticket_reopen_days: int = Field(default=7, validation_alias="TICKET_REOPEN_DAYS")
    ticket_description_max_len: int = Field(
        default=100_000, ge=1, validation_alias="TICKET_DESCRIPTION_MAX_LEN"
    )
    ticket_reply_max_len: int = Field(
        default=100_000, ge=1, validation_alias="TICKET_REPLY_MAX_LEN"
    )

    @field_validator("*", mode="before")
    @classmethod
    def strip_env_crlf(cls, value: object) -> object:
        if isinstance(value, str):
            return value.rstrip("\r")
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().strip('"').strip("'")
        return value

    @classmethod
    def settings_customise_sources(  # type: ignore[reportIncompatibleMethodOverride]
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings, env_settings)

    @model_validator(mode="after")
    def validate_settings(self) -> Self:
        url = (self.database_url or "").strip()
        if not url:
            msg = "DATABASE_URL is empty. Set it in deploy/.env.dev or Docker env."
            raise ValueError(msg)
        try:
            make_url(url)
        except Exception as exc:
            msg = f"DATABASE_URL is not a valid SQLAlchemy URL: {exc}"
            raise ValueError(msg) from exc

        from app.utils.mfa_ttl import (
            is_protected_environment,
            normalize_environment,
            parse_mfa_ttl_days,
        )

        self.environment = normalize_environment(self.environment)

        if self.environment == "demo":
            self.mfa_enabled = False
            self.mfa_totp_key = ""
            self.mfa_totp_keys = ""
            self.mfa_totp_active_key = ""
            self.smtp_server = ""
            self.smtp_user = ""
            self.smtp_pass = ""
            self.email_from = ""

        if self.environment != "development" and (
            not self.storage_secret or self.storage_secret == _DEV_STORAGE_SECRET
        ):
            msg = (
                "STORAGE_SECRET must be set to a strong value when "
                "ENVIRONMENT=demo, preprod or prod"
            )
            raise ValueError(msg)

        if self.session_absolute_max_seconds < self.session_max_age_seconds:
            msg = "SESSION_ABSOLUTE_MAX_SECONDS must be >= SESSION_MAX_AGE_SECONDS"
            raise ValueError(msg)

        if self.password_min_len > self.password_max_len:
            msg = "PASSWORD_MIN_LEN must be <= PASSWORD_MAX_LEN"
            raise ValueError(msg)

        try:
            parse_mfa_ttl_days(self.mfa_ttl)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "MFA_TTL must be a number of days, e.g. 30 or 30d (1–365)"
            ) from exc
        if (
            self.mfa_enabled
            and is_protected_environment(self.environment)
            and not self.smtp_configured
        ):
            raise ValueError(
                "MFA_ENABLED requires SMTP when ENVIRONMENT is preprod or prod"
            )
        if self.mfa_totp_available:
            from app.utils.totp_keyring import TotpKeyringError, parse_keyring

            try:
                parse_keyring(
                    single=self.mfa_totp_key,
                    multi=self.mfa_totp_keys,
                    active=self.mfa_totp_active_key,
                )
            except TotpKeyringError as exc:
                raise ValueError(str(exc)) from exc
            if not self.mfa_enabled:
                raise ValueError("MFA_TOTP_KEY/MFA_TOTP_KEYS require MFA_ENABLED=true")

        if self.smtp_use_ssl and self.smtp_use_starttls:
            raise ValueError(
                "SMTP_USE_SSL and SMTP_USE_STARTTLS cannot both be enabled"
            )
        if self.smtp_server.strip() and not (
            self.smtp_use_ssl or self.smtp_use_starttls
        ):
            raise ValueError("SMTP must use SSL or STARTTLS")

        self.app_base_url = self.app_base_url.strip().rstrip("/")
        return self

    @property
    def mfa_ttl_days(self) -> int:
        from app.utils.mfa_ttl import parse_mfa_ttl_days

        return parse_mfa_ttl_days(self.mfa_ttl)

    @property
    def mfa_totp_available(self) -> bool:
        return bool(
            (self.mfa_totp_keys or "").strip() or (self.mfa_totp_key or "").strip()
        )

    @property
    def mfa_totp_keyring(self) -> tuple[dict[int, bytes], int]:
        from app.utils.totp_keyring import parse_keyring

        return parse_keyring(
            single=self.mfa_totp_key,
            multi=self.mfa_totp_keys,
            active=self.mfa_totp_active_key,
        )

    @property
    def demo_mode(self) -> bool:
        return self.environment == "demo"

    @property
    def smtp_configured(self) -> bool:
        if self.demo_mode:
            return False
        return bool(self.smtp_server.strip())

    @property
    def email_from_address(self) -> str:
        return (self.email_from or self.smtp_user).strip()

    def trusted_hosts_list(self) -> list[str]:
        hosts = [h.strip() for h in self.trusted_hosts.split(",") if h.strip()]
        return hosts or ["localhost", "127.0.0.1"]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def resolve_upload_dir() -> Path:
    settings = get_settings()
    path = Path(settings.upload_dir)
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_log_dir() -> Path:
    settings = get_settings()
    path = Path(settings.log_dir)
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_root() -> Path:
    return _PROJECT_ROOT
