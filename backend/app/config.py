from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "postgresql://healthjournal:healthjournal@localhost:5432/healthjournal"
    jwt_secret: str = "development-only-change-me-use-at-least-32-bytes"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 90
    healthjournal_telegram_bot_token: str | None = None
    healthjournal_telegram_bot_username: str | None = "pressureJournal_bot"
    healthjournal_legacy_database_url: str | None = None
    care_notification_batch_size: int = 20
    care_notification_max_attempts: int = 5
    care_notification_poll_seconds: int = 10
    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        if len(value.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 bytes")
        return value

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

@lru_cache
def get_settings() -> Settings:
    return Settings()
