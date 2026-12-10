"""Application settings loaded from environment variables / `.env`.

Secrets are never stored in source code; everything comes from the environment.
"""

from __future__ import annotations

from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration object.

    Field names are case-insensitive and read from the environment (e.g.
    ``BOT_TOKEN``). ``extra="ignore"`` lets us safely add new settings later
    without breaking existing deployments.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Telegram -----------------------------------------------------------
    bot_token: str = ""

    # Telegram user IDs that become SUPERADMIN on first /start.
    superadmin_ids: list[int] = []

    # --- Databases / brokers -------------------------------------------------
    database_url: str = (
        "postgresql+asyncpg://dutynotify:dutynotify@localhost:5432/dutynotify"
    )
    database_url_sync: str = (
        "postgresql+psycopg://dutynotify:dutynotify@localhost:5432/dutynotify"
    )
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # --- General --------------------------------------------------------------
    app_timezone: str = "Europe/Moscow"
    log_level: str = "INFO"

    # --- Notifications ---------------------------------------------------------
    # Max Telegram API calls per second for the delivery worker.
    telegram_rate_limit: int = 25
    notification_max_attempts: int = 5
    notification_retry_base_delay: int = 5

    # --- Modules ----------------------------------------------------------------
    # Comma-separated forced ON/OFF list, used mainly for tests/bootstrap.
    modules_enabled_override: str = ""

    # --- Lost & found -------------------------------------------------------------
    lost_found_default_ttl_days: int = 30

    @field_validator("superadmin_ids", mode="before")
    @classmethod
    def _parse_superadmin_ids(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return []
            return [int(part) for part in value.split(",") if part.strip()]
        return value

    @property
    def tz(self) -> ZoneInfo:
        """Organization timezone as a :class:`zoneinfo.ZoneInfo`."""
        return ZoneInfo(self.app_timezone)

    @property
    def module_override_set(self) -> set[str] | None:
        """Parsed ``MODULES_ENABLED_OVERRIDE`` or ``None`` when unset."""
        value = self.modules_enabled_override.strip()
        if not value:
            return None
        return {name.strip() for name in value.split(",") if name.strip()}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()


settings: Settings = get_settings()
