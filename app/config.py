"""Environment-based configuration. Secrets live only here, server-side."""

from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY")
    )
    gemini_model: str = Field(default="gemini-3.8-flash", validation_alias="GEMINI_MODEL")
    gemini_temperature: float | None = Field(default=None, ge=0, le=2)
    gemini_timeout_seconds: float = Field(default=90, gt=0, le=300)
    gemini_max_attempts: int = Field(default=3, ge=1, le=6)
    gemini_max_output_tokens: int = Field(default=16384, ge=512, le=65536)

    max_input_chars: int = Field(default=1500, ge=50, le=10_000)
    rate_limit_per_minute: int = Field(default=12, ge=1, le=600)
    cache_ttl_seconds: int = Field(default=900, ge=0)
    log_level: str = "INFO"
    cors_origins: str = ""  # comma-separated; empty = same-origin only

    @property
    def gemini_configured(self) -> bool:
        key = self.gemini_api_key.get_secret_value().strip() if self.gemini_api_key else ""
        return bool(key)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
