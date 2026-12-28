from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "postgresql://healthjournal:healthjournal@localhost:5432/healthjournal"
    jwt_secret: str = "development-only-change-me"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 90
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

@lru_cache
def get_settings() -> Settings:
    return Settings()
