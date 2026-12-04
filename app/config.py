"""Environment-based configuration. Secrets live only here, server-side."""

from __future__ import annotations

import re
from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration, read from the environment and `.env`. Secrets are `SecretStr`. Validators reject a fallback model that equals
    the primary, an access token shorter than 16 characters, and a deadline shorter than one attempt.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: SecretStr | None = Field(default=None, validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"))
    gemini_model: str = Field(default="gemini-3.6-flash", validation_alias="GEMINI_MODEL")
    # Optional second model, off by default. It is tried ONLY after the primary model has used up its retries on a transient fault (429, 5xx,
    # timeout, connection failure). It is never used for a permanent error (bad key, bad request, unknown model) or for our own refusals (a spent
    # call budget), and its calls count against the same budget, concurrency cap and end-to-end deadline. Every result names the model that answered.
    gemini_fallback_model: str | None = Field(default=None, validation_alias="GEMINI_FALLBACK_MODEL")
    gemini_temperature: float | None = Field(default=None, ge=0, le=2)
    gemini_timeout_seconds: float = Field(default=90, gt=0, le=300)
    gemini_max_attempts: int = Field(default=3, ge=1, le=6)
    gemini_max_output_tokens: int = Field(default=16384, ge=512, le=65536)
    # Upper bound on Gemini calls in flight at once (the consolidated report asks for up to five in parallel). Calls above the
    # limit wait their turn; the wait counts against the deadline below.
    gemini_max_concurrency: int = Field(default=4, ge=1, le=32)
    # Budget for ONE analysis end to end: every attempt, every backoff, the repair attempt and any wait for a free slot.
    # Without it the worst case is (attempts x 2 for the repair) x per-attempt timeout, about nine minutes with the defaults.
    # Default (unset): the larger of 240 s and twice the per-attempt timeout.
    gemini_deadline_seconds: float | None = Field(default=None, gt=0, le=1800)

    # Most Gemini calls this process makes per hour in total, retries included (0 = unlimited). It bounds spend whatever the number of clients;
    # the default is generous for a demonstration (a full report is 5 calls) while capping a runaway at a known number.
    gemini_max_calls_per_hour: int = Field(default=600, ge=0, le=1_000_000)

    # Optional shared secret. When set, the Gemini-backed routes and /api/metrics require it ("Authorization: Bearer <token>" or "X-API-Key").
    # It authenticates a deployment, not a person: there are no users or roles. Unset (the default) leaves the demo open, as before.
    api_access_token: SecretStr | None = Field(default=None, validation_alias="API_ACCESS_TOKEN")

    max_input_chars: int = Field(default=1500, ge=50, le=10_000)
    rate_limit_per_minute: int = Field(default=12, ge=1, le=600)
    # Most distinct clients the rate limiter tracks at once. Beyond it, clients not yet tracked share ONE overflow allowance (throttled, never
    # exempt), so memory stays bounded however many addresses a flood uses. Worst case is about max_clients x rate_limit_per_minute timestamps.
    rate_limit_max_clients: int = Field(default=10_000, ge=2, le=1_000_000)
    # The whole request body must arrive within this many seconds or the answer is 408 and no route runs. One deadline for the complete body, so
    # trickled bytes cannot extend it. Bodies are at most 64 KB, so the default is generous. It cannot cover slow request headers (a proxy must).
    request_body_timeout_seconds: float = Field(default=15.0, gt=0, le=300)
    cache_ttl_seconds: int = Field(default=900, ge=0)
    log_level: str = "INFO"
    cors_origins: str = ""  # comma-separated; empty = same-origin only

    @field_validator("api_access_token", mode="before")
    @classmethod
    def _blank_token_means_unset(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("gemini_fallback_model", mode="before")
    @classmethod
    def _blank_fallback_means_off(cls, value):
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @model_validator(mode="after")
    def _fallback_is_a_different_valid_model(self) -> Settings:
        fallback = self.gemini_fallback_model
        if fallback is None:
            return self
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{1,80}", fallback):
            raise ValueError("GEMINI_FALLBACK_MODEL is not a plausible model id (letters, digits, '.', '_', '-', '/')")
        if fallback.lower() == self.gemini_model.strip().lower():
            raise ValueError("GEMINI_FALLBACK_MODEL must differ from GEMINI_MODEL, or it would only repeat the same failing model")
        return self

    @model_validator(mode="after")
    def _token_is_not_trivially_guessable(self) -> Settings:
        if self.api_access_token is not None and len(self.api_access_token.get_secret_value().strip()) < 16:
            raise ValueError(
                'API_ACCESS_TOKEN must be at least 16 characters (for example the output of: python -c "import secrets; print(secrets.token_urlsafe(24))")'
            )
        return self

    @model_validator(mode="after")
    def _deadline_covers_one_attempt(self) -> Settings:
        if self.gemini_deadline_seconds is not None and self.gemini_deadline_seconds < self.gemini_timeout_seconds:
            raise ValueError("GEMINI_DEADLINE_SECONDS must be at least GEMINI_TIMEOUT_SECONDS, or no attempt could ever finish")
        return self

    @property
    def effective_deadline_seconds(self) -> float:
        """The end-to-end budget for one analysis: GEMINI_DEADLINE_SECONDS if set, otherwise the larger of 240 s and twice the per-
        attempt timeout.
        """
        return self.gemini_deadline_seconds if self.gemini_deadline_seconds is not None else max(240.0, 2 * self.gemini_timeout_seconds)

    @property
    def gemini_configured(self) -> bool:
        """True when a non-blank Gemini API key is present."""
        key = self.gemini_api_key.get_secret_value().strip() if self.gemini_api_key else ""
        return bool(key)

    @property
    def cors_origin_list(self) -> list[str]:
        """CORS_ORIGINS as a list of trimmed origins; empty means CORS is off."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """The process-wide Settings, created once and cached."""
    return Settings()
