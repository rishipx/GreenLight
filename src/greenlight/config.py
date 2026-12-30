"""Settings from environment variables and an optional ``.env`` file. See docs/setup.md."""

import logging
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REQUIRED_IN_PRODUCTION = (
    "telegram_bot_token",
    "telegram_admin_ids",
    "telegram_webhook_secret",
    "ingest_api_key",
    "read_api_key",
    "alertmanager_webhook_secret",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./greenlight.db"

    llm_api_key: str | None = None
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-120b"

    telegram_bot_token: str | None = None
    telegram_admin_ids: str = ""
    telegram_webhook_secret: str | None = None

    ingest_api_key: str | None = None
    read_api_key: str | None = None
    alertmanager_webhook_secret: str | None = None

    remediation_mode: Literal["dry-run", "execute"] = "dry-run"
    remediation_timeout_seconds: int = 15
    approval_ttl_seconds: int = 300

    max_request_bytes: int = 65536
    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60
    dedupe_window_seconds: int = 300

    worker_poll_seconds: float = 1.0
    worker_lease_seconds: int = 60
    worker_max_attempts: int = 3

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def admin_ids(self) -> set[int]:
        return {int(x) for x in self.telegram_admin_ids.split(",") if x.strip()}

    def production_errors(self) -> list[str]:
        return [f"{name.upper()} must be set" for name in _REQUIRED_IN_PRODUCTION if not getattr(self, name)]

    @model_validator(mode="after")
    def check_worker_limits(self):
        if self.worker_max_attempts < 1:
            raise ValueError("WORKER_MAX_ATTEMPTS must be at least 1")
        if self.remediation_timeout_seconds < 1:
            raise ValueError("REMEDIATION_TIMEOUT_SECONDS must be at least 1")
        if self.worker_lease_seconds <= self.remediation_timeout_seconds:
            raise ValueError("WORKER_LEASE_SECONDS must exceed REMEDIATION_TIMEOUT_SECONDS")
        return self


settings = Settings()


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs full URLs at INFO, and the Telegram URL contains the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
