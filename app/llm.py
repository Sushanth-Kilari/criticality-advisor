"""Gemini through LangChain: one client, structured output, bounded retries, safe errors.

Uses `langchain_google_genai.ChatGoogleGenerativeAI` (the maintained integration; it sits on the
`google-genai` SDK, not the deprecated `google-generativeai`). Structured output uses
`with_structured_output(<Pydantic model>, method="json_schema")`, i.e. Gemini-native JSON-schema
constrained decoding, composed with a `ChatPromptTemplate` through LCEL (`prompt | model`).

Retries: only genuinely transient failures (429, 5xx, timeouts, connection errors) are retried,
with exponential backoff plus jitter and a hard attempt limit. Authentication, permission,
not-found, invalid-request and output-validation problems are permanent and never retried.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Protocol, TypeVar

import httpx
from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    OutputParserException,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, SecretStr, ValidationError
from tenacity import AsyncRetrying, RetryError, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from app.config import Settings
from app.errors import (
    AdvisorError,
    AuthenticationFailedError,
    ConfigurationError,
    InvalidInputError,
    ModelUnavailableError,
    OutputValidationError,
    RateLimitedError,
    UpstreamUnavailableError,
)
from app.safety import scrub_secrets

log = logging.getLogger("advisor.llm")

T = TypeVar("T", bound=BaseModel)

_TRANSIENT_TYPES: tuple[type[BaseException], ...] = (
    ModelRateLimitError, ModelAPIError, TimeoutError, asyncio.TimeoutError, httpx.TimeoutException, httpx.TransportError,
)
_PERMANENT_TYPES: tuple[type[BaseException], ...] = (
    ModelAuthenticationError, ModelPermissionDeniedError, ModelNotFoundError, ModelInvalidRequestError,
    OutputParserException, ValidationError,
)


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, _PERMANENT_TYPES):
        return False
    return isinstance(exc, _TRANSIENT_TYPES)


def translate_error(exc: BaseException, *secrets: str) -> AdvisorError:
    """Map any provider/library exception to a safe AdvisorError (no stack trace, key or path leaks)."""
    if isinstance(exc, AdvisorError):
        return exc
    if isinstance(exc, (ModelAuthenticationError, ModelPermissionDeniedError)):
        return AuthenticationFailedError()
    if isinstance(exc, ModelNotFoundError):
        return ModelUnavailableError()
    if isinstance(exc, ModelRateLimitError):
        return RateLimitedError()
    if isinstance(exc, ModelInvalidRequestError):
        return InvalidInputError("Gemini could not process this request (it may be too large or unsupported). Try a shorter input.")
    if isinstance(exc, (OutputParserException, ValidationError)):
        err = OutputValidationError()
        err.detail = scrub_secrets(str(exc), *secrets)[:1500]
        return err
    if isinstance(exc, _TRANSIENT_TYPES):
        return UpstreamUnavailableError()
    return AdvisorError()


class ModelGateway(Protocol):
    """What the service needs from an LLM. Tests inject fakes; production uses GeminiGateway."""

    async def ainvoke_structured(self, prompt: ChatPromptTemplate, variables: dict[str, Any], schema: type[T]) -> T: ...

    @property
    def model_name(self) -> str: ...


class GeminiGateway:
    def __init__(
        self,
        settings: Settings,
        model_factory: Callable[[], BaseChatModel] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._settings = settings
        self._sleep = sleep
        self._model_factory = model_factory or self._default_factory
        self._model: BaseChatModel | None = None  # created once, reused for every request
        self._structured: dict[type[BaseModel], Any] = {}

    @property
    def model_name(self) -> str:
        return self._settings.gemini_model

    def _secrets(self) -> tuple[str, ...]:
        k = self._settings.gemini_api_key
        return (k.get_secret_value(),) if k else ()

    def _default_factory(self) -> BaseChatModel:
        from langchain_google_genai import ChatGoogleGenerativeAI  # imported lazily: keeps startup and tests light

        s = self._settings
        kwargs: dict[str, Any] = {
            "model": s.gemini_model,
            "api_key": SecretStr(s.gemini_api_key.get_secret_value()) if s.gemini_api_key else None,
            "timeout": s.gemini_timeout_seconds,
            "max_retries": 0,  # retries are handled once, here, with backoff and jitter
            "max_output_tokens": s.gemini_max_output_tokens,
        }
        if s.gemini_temperature is not None:  # otherwise keep Google's default (recommended for Gemini 3)
            kwargs["temperature"] = s.gemini_temperature
        return ChatGoogleGenerativeAI(**kwargs)

    def _get_model(self) -> BaseChatModel:
        if not self._settings.gemini_configured:
            raise ConfigurationError()
        if self._model is None:
            self._model = self._model_factory()
        return self._model

    def _structured_for(self, schema: type[T]) -> Any:
        if schema not in self._structured:
            self._structured[schema] = self._get_model().with_structured_output(schema, method="json_schema")
        return self._structured[schema]

    async def ainvoke_structured(self, prompt: ChatPromptTemplate, variables: dict[str, Any], schema: type[T]) -> T:
        chain = prompt | self._structured_for(schema)  # LCEL: template -> Gemini (schema-constrained)
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._settings.gemini_max_attempts),
            wait=wait_exponential_jitter(initial=1.0, max=15.0, jitter=1.0),
            retry=retry_if_exception(is_transient),
            reraise=True,
            sleep=self._sleep,
            before_sleep=lambda rs: log.warning(
                "transient Gemini failure; retrying (attempt %s of %s): %s",
                rs.attempt_number, self._settings.gemini_max_attempts, type(rs.outcome.exception()).__name__,
            ),
        )
        try:
            result = await retrying(chain.ainvoke, variables)
        except RetryError as exc:  # pragma: no cover - reraise=True makes this unreachable
            raise translate_error(exc.last_attempt.exception() or exc, *self._secrets()) from None
        except Exception as exc:
            err = translate_error(exc, *self._secrets())
            log.error("Gemini call failed: %s (%s)", err.code, scrub_secrets(type(exc).__name__, *self._secrets()))
            raise err from None
        if result is None:  # LangChain can return None on a malformed tool call; never accept silently
            err = OutputValidationError()
            err.detail = "The model returned no structured object."
            raise err
        if isinstance(result, dict):
            try:
                return schema.model_validate(result)
            except ValidationError as exc:
                raise translate_error(exc, *self._secrets()) from None
        if not isinstance(result, schema):
            raise OutputValidationError()
        return result
