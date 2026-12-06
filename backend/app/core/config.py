"""Environment-based configuration.

Every tunable value used by the application is declared here and read from environment
variables (or a ``.env`` file in development). Nothing security-relevant has a usable default:
the JWT secret and database URL must be supplied explicitly.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- general -----------------------------------------------------------------------
    app_name: str = "ColdChain Guardian"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"
    api_prefix: str = "/api/v1"
    frontend_base_url: str = "http://localhost:8080"

    # --- database ----------------------------------------------------------------------
    database_url: str = Field(..., description="SQLAlchemy URL, e.g. postgresql+psycopg://user:pw@host/db")
    db_pool_size: int = 10
    db_max_overflow: int = 10
    timescaledb_enabled: bool = False

    # --- security ----------------------------------------------------------------------
    jwt_secret: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 480
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    password_min_length: int = 12
    login_rate_limit_attempts: int = 10
    login_rate_limit_window_seconds: int = 300
    account_lockout_threshold: int = 5
    account_lockout_minutes: int = 15

    # --- bootstrap / seed ----------------------------------------------------------------
    organization_code: str = "ORG-001"
    organization_name: str = "Example Pharma Distribution"
    default_timezone: str = "UTC"
    initial_admin_username: str | None = None
    initial_admin_password: str | None = None
    initial_admin_email: str | None = None
    seed_sample_data: bool = False

    # --- MQTT ----------------------------------------------------------------------------
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_tls: bool = False
    mqtt_ca_file: str | None = None
    mqtt_topic_prefix: str = "coldchain"
    mqtt_ingestor_username: str | None = None
    mqtt_ingestor_password: str | None = None
    mqtt_ingestor_client_id: str = "coldchain-ingestor"
    mqtt_keepalive_seconds: int = 30
    mqtt_device_auth_mode: Literal["dynsec", "none"] = "dynsec"
    mqtt_dynsec_admin_username: str | None = None
    mqtt_dynsec_admin_password: str | None = None
    mqtt_provisioning_timeout_seconds: float = 5.0

    # --- telemetry validation --------------------------------------------------------------
    max_future_skew_seconds: int = 300
    max_reading_age_days: int = 30
    max_batch_size: int = 500
    temperature_physical_min_c: float = -100.0
    temperature_physical_max_c: float = 150.0

    # --- worker scheduling -------------------------------------------------------------------
    status_monitor_interval_seconds: int = 15
    # Offline detection waits until ingestion has been connected this long (avoids false alarms
    # while a backlog is being processed after an outage).
    connectivity_grace_seconds: int = Field(default=60, ge=0)
    retrospective_interval_seconds: int = 20
    calibration_check_interval_seconds: int = 3600
    escalation_check_interval_seconds: int = 60
    email_dispatch_interval_seconds: int = 15

    # --- notifications (SMTP optional) ------------------------------------------------------
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "coldchain-guardian@localhost"
    smtp_starttls: bool = True
    smtp_max_attempts: int = 5

    # --- simulator control (development / validation only) ----------------------------------
    simulator_control_url: str | None = None
    simulator_control_token: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _reject_placeholder_secrets(self) -> Settings:
        # .env.example ships "change-me" placeholders; running with them would mean publicly known
        # secrets (JWT signing key, admin/broker passwords). scripts/init-env.sh generates real ones.
        secrets = {
            "JWT_SECRET": self.jwt_secret,
            "DATABASE_URL": self.database_url,
            "INITIAL_ADMIN_PASSWORD": self.initial_admin_password,
            "MQTT_DYNSEC_ADMIN_PASSWORD": self.mqtt_dynsec_admin_password,
            "MQTT_INGESTOR_PASSWORD": self.mqtt_ingestor_password,
            "SMTP_PASSWORD": self.smtp_password,
            "SIMULATOR_CONTROL_TOKEN": self.simulator_control_token,
        }
        placeholders = [name for name, value in secrets.items() if value and "change-me" in value.lower()]
        if placeholders:
            raise ValueError(
                f"placeholder secret(s) from .env.example still in use: {', '.join(placeholders)}; "
                "run scripts/init-env.sh or set real values"
            )
        return self

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host)

    @property
    def simulator_enabled(self) -> bool:
        return bool(self.simulator_control_url)


class ConfigurationError(RuntimeError):
    """Invalid configuration. The message names the settings and problems, never their values."""


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        # pydantic's own message echoes input values, which here include secrets: report only
        # the setting names and problems, and drop the original exception (``from None``).
        problems = "; ".join(
            f"{'.'.join(str(part) for part in err['loc']).upper() or 'settings'}: {err['msg']}"
            for err in exc.errors(include_input=False, include_url=False, include_context=False)
        )
        raise ConfigurationError(f"invalid configuration: {problems}") from None
