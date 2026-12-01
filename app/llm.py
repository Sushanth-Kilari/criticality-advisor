"""Gemini through LangChain: one client, structured output, bounded retries, safe errors.

Uses `langchain_google_genai.ChatGoogleGenerativeAI` (the maintained integration; it sits on the
`google-genai` SDK, not the deprecated `google-generativeai`). Structured output uses
`with_structured_output(<Pydantic model>, method="json_schema")`, i.e. Gemini-native JSON-schema
constrained decoding, composed with a `ChatPromptTemplate` through LCEL (`prompt | model`).

Retries: only genuinely transient failures (429, 5xx, timeouts, connection errors) are retried,
with exponential backoff plus jitter and a hard attempt limit. Authentication, permission,
not-found, invalid-request and output-validation problems are permanent and never retried.

Lifecycle of one call (see `GeminiGateway._attempt`): wait for a free slot (bounded concurrency), then call Gemini under a hard
timeout, record duration/queue wait/token usage (only when the provider reports it), and let tenacity decide whether a failure is
worth another attempt. Cancellation (`asyncio.CancelledError`) is never caught or retried: it releases the slot and propagates.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, TypeVar

from langchain_core.callbacks import BaseCallbackHandler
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
from langchain_core.outputs import LLMResult
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, SecretStr, ValidationError
from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from app.budget import CallBudget
from app.config import Settings
from app.errors import (
    AdvisorError,
    AuthenticationFailedError,
    ConfigurationError,
    ModelUnavailableError,
    OutputValidationError,
    RateLimitedError,
    UpstreamRejectedError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from app.metrics import Metrics
from app.metrics import metrics as default_metrics
from app.safety import scrub_secrets

log = logging.getLogger("advisor.llm")

T = TypeVar("T", bound=BaseModel)


def _transport_error_types() -> tuple[type[BaseException], ...]:
    """Timeout and network error classes of every HTTP backend the Google GenAI SDK can use.

    google-genai 3.x requires `httpx2` and uses it by default. httpx2 is a fork under its own import name, so
    its exceptions are NOT subclasses of `httpx`'s: catching only `httpx.TimeoutException` silently missed real
    timeouts (observed against the installed SDK: the classes raised are `httpx2.ReadTimeout`/`ConnectTimeout`).
    The SDK can be switched to plain httpx with GOOGLE_GENAI_HTTP_CLIENT, so handle whichever is installed.
    """
    found: list[type[BaseException]] = []
    for name in ("httpx2", "httpx"):
        try:
            module = importlib.import_module(name)
        except ImportError:
            continue
        found.extend(getattr(module, cls) for cls in ("TimeoutException", "NetworkError", "RemoteProtocolError") if hasattr(module, cls))
    return tuple(found)


_TRANSPORT_ERRORS = _transport_error_types()
_TIMEOUT_TYPES: tuple[type[BaseException], ...] = (
    TimeoutError,
    *(t for t in _TRANSPORT_ERRORS if t.__name__ == "TimeoutException"),
)
UPSTREAM_RATE_LIMIT_HINT_SECONDS = 30  # a hint for Retry-After: Google's own retry delay is not parsed
_TRANSIENT_TYPES: tuple[type[BaseException], ...] = (
    ModelRateLimitError,
    ModelAPIError,
    TimeoutError,
    ConnectionError,
    *_TRANSPORT_ERRORS,
)
# A 200 response whose *body* is not JSON (proxy or captive-portal page, truncated stream) surfaces as a bare
# json.JSONDecodeError from the SDK. It is an upstream fault, not a model answer, so it is treated as transient.
_MALFORMED_BODY = json.JSONDecodeError
_PERMANENT_TYPES: tuple[type[BaseException], ...] = (
    ModelAuthenticationError,
    ModelPermissionDeniedError,
    ModelNotFoundError,
    ModelInvalidRequestError,
    OutputParserException,
    ValidationError,
)
_TRANSIENT_STATUS = {408, 425, 429, 500, 502, 503, 504}


def _chain(exc: BaseException | None):
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def _status_code(exc: BaseException) -> int | None:
    """HTTP status from a google-genai APIError (or similar) anywhere in the cause chain."""
    for e in _chain(exc):
        for attr in ("code", "status_code"):
            value = getattr(e, attr, None)
            if isinstance(value, int) and 100 <= value <= 599:
                return value
    return None


def is_transient(exc: BaseException) -> bool:
    """Retry only genuinely transient faults: rate limits, 5xx, timeouts, connection failures, garbled bodies."""
    if isinstance(exc, AdvisorError):
        return False  # our own decisions (budget exhausted, ...) carry an HTTP status attribute and must never be mistaken for a provider fault
    if isinstance(exc, _PERMANENT_TYPES):
        return False
    if isinstance(exc, (*_TRANSIENT_TYPES, _MALFORMED_BODY)):
        return True
    status = _status_code(exc)
    return status in _TRANSIENT_STATUS


_UNSAFE_DIAG_CHARS = re.compile(r"[^A-Za-z0-9_.\[\]:,()'/ %-]")


def _clean(text: object, limit: int) -> str:
    return _UNSAFE_DIAG_CHARS.sub("?", str(text))[:limit]


def validation_diagnostics(exc: BaseException, max_errors: int = 6, max_chars: int = 1000) -> str:
    """Bounded, value-free explanation of a validation failure, safe to show the model for one repair attempt.

    It contains only field paths and pydantic error codes/messages. It never contains the rejected values or
    any raw model text (LangChain's own exception message embeds the whole completion, so `str(exc)` must not
    be used), and it is restricted to a conservative character set so it cannot close prompt delimiters.
    Each line is short enough that `max_errors` failing fields always fit inside `max_chars`.
    """
    for e in _chain(exc):
        if isinstance(e, ValidationError):
            lines = []
            for i, err in enumerate(e.errors(include_url=False, include_context=False, include_input=False)[: max_errors * 3]):
                where = _clean(".".join(str(p) for p in err.get("loc", ())), 50)
                code = _clean(err.get("type", ""), 30)
                # the first few failures get the short message; the rest only path and code so every field is named
                lines.append(f"{where}: {code}: {_clean(err.get('msg', ''), 60)}" if i < max_errors else f"{where}: {code}")
            return "\n".join(lines)[:max_chars]
    if any(isinstance(e, json.JSONDecodeError) for e in _chain(exc)):
        return "The previous output was not valid JSON."
    return "The previous output did not match the required schema."


def describe_failure(exc: BaseException, *secrets: str) -> str:
    """Internal diagnostic for logs only: exception class chain and HTTP status, scrubbed and bounded."""
    names = " <- ".join(f"{type(e).__module__}.{type(e).__name__}" for e in _chain(exc))
    status = _status_code(exc)
    return scrub_secrets(f"{names}" + (f" status={status}" if status else ""), *secrets)[:300]


def translate_error(exc: BaseException, *secrets: str) -> AdvisorError:
    """Map any provider/library exception to a safe AdvisorError (no stack trace, key or path leaks)."""
    if isinstance(exc, AdvisorError):
        return exc
    if isinstance(exc, (ModelAuthenticationError, ModelPermissionDeniedError)):
        return AuthenticationFailedError()
    if isinstance(exc, ModelNotFoundError):
        return ModelUnavailableError()
    if isinstance(exc, ModelRateLimitError) or _status_code(exc) == 429:
        return RateLimitedError(retry_after=UPSTREAM_RATE_LIMIT_HINT_SECONDS)
    if isinstance(exc, ModelInvalidRequestError):
        # HTTP 400 from Gemini: the request is built by this server, so this is a server-side defect (found live: an unservable
        # schema), not user input. It must not be reported to the user as "your input is wrong".
        return UpstreamRejectedError()
    if isinstance(exc, (OutputParserException, ValidationError)):
        err = OutputValidationError()
        err.detail = validation_diagnostics(exc)
        return err
    if _status_code(exc) == 504 or any(isinstance(e, _TIMEOUT_TYPES) for e in _chain(exc)):
        return UpstreamTimeoutError()
    if is_transient(exc):
        return UpstreamUnavailableError()
    return AdvisorError()


_ARRAY_BOUNDS = ("minItems", "maxItems")


def gemini_json_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema sent to Gemini: the Pydantic schema WITHOUT array length bounds.

    Found by a live run (see docs/ARCHITECTURE.md): with `minItems`/`maxItems` in the schema, Gemini answers HTTP 400 "the specified
    schema produces a constraint that has too many states for serving", because the bounds are nested (arrays of objects that contain
    arrays). Without them the same request is accepted. Removing them from the REQUEST loses no safety: the model's reply is validated
    against the full Pydantic class (exactly five advantages, five disadvantages, five comparisons, ...) and a violation takes the
    existing repair-then-reject path. The bound is stated in each array's description so the model still sees it.
    """

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            out = {k: walk(v) for k, v in node.items() if k not in _ARRAY_BOUNDS}
            low, high = node.get("minItems"), node.get("maxItems")
            if low is not None or high is not None:
                note = (
                    f"Exactly {low} items."
                    if low == high
                    else f"Between {low or 0} and {high if high is not None else 'any number of'} items."
                )
                out["description"] = f"{out['description']} {note}" if out.get("description") else note
            return out
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema.model_json_schema())


class ModelGateway(Protocol):
    """What the service needs from an LLM. Tests inject fakes; production uses GeminiGateway."""

    async def ainvoke_structured(self, prompt: ChatPromptTemplate, variables: dict[str, Any], schema: type[T]) -> T: ...

    @property
    def model_name(self) -> str: ...


_HARD_TIMEOUT_GRACE_SECONDS = 5.0  # backstop beyond the transport timeout (which restarts whenever bytes keep trickling in)


class _UsageCallback(BaseCallbackHandler):
    """Records provider-reported token usage. It never estimates: if the provider reports nothing, nothing is recorded."""

    run_inline = True  # a trivial counter: no thread hop

    def __init__(self, metrics: Metrics) -> None:
        self._metrics = metrics

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generations in response.generations:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None)
                if not isinstance(usage, dict):
                    continue
                tokens_in, tokens_out = usage.get("input_tokens"), usage.get("output_tokens")
                if isinstance(tokens_in, int) and isinstance(tokens_out, int) and tokens_in >= 0 and tokens_out >= 0:
                    self._metrics.inc("tokens_input_total", tokens_in)
                    self._metrics.inc("tokens_output_total", tokens_out)
                    self._metrics.inc("token_usage_reported_calls_total")
                    return


class GeminiGateway:
    """The only place that talks to Gemini (through LangChain's ChatGoogleGenerativeAI): structured output, bounded concurrency, a call
    budget, a hard timeout, retries for transient faults only, an optional fallback model, and translation of every failure into a
    safe AdvisorError.
    """

    def __init__(
        self,
        settings: Settings,
        model_factory: Callable[[], BaseChatModel] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        metrics: Metrics | None = None,
        budget: CallBudget | None = None,
        fallback_factory: Callable[[], BaseChatModel] | None = None,
    ) -> None:
        self._settings = settings
        self._sleep = sleep
        self._model_factory = model_factory or self._default_factory
        self._fallback_factory = fallback_factory or self._default_fallback_factory
        self._model: BaseChatModel | None = None  # created once, reused for every request
        self._fallback: BaseChatModel | None = None  # created only if a fallback is ever needed
        self._structured: dict[type[BaseModel], Any] = {}
        self._fallback_structured: dict[type[BaseModel], Any] = {}
        self._metrics = metrics or default_metrics
        self._usage = _UsageCallback(self._metrics)
        self._budget = budget or CallBudget(settings.gemini_max_calls_per_hour, metrics=self._metrics)
        self._slots: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None
        self._metrics.gauge_set("gemini_concurrency_limit", settings.gemini_max_concurrency)

    def _semaphore(self) -> asyncio.Semaphore:
        """One semaphore per running event loop (a semaphore must not be shared between loops)."""
        loop = asyncio.get_running_loop()
        if self._slots is None or self._slots[0] is not loop:
            self._slots = (loop, asyncio.Semaphore(self._settings.gemini_max_concurrency))
        return self._slots[1]

    @property
    def model_name(self) -> str:
        """The primary model id (GEMINI_MODEL)."""
        return self._settings.gemini_model

    def _secrets(self) -> tuple[str, ...]:
        k = self._settings.gemini_api_key
        return (k.get_secret_value(),) if k else ()

    @property
    def fallback_model_name(self) -> str | None:
        """The fallback model id (GEMINI_FALLBACK_MODEL), or None when no fallback is configured."""
        return self._settings.gemini_fallback_model

    def _default_factory(self) -> BaseChatModel:
        return self._build_client(self._settings.gemini_model)

    def _default_fallback_factory(self) -> BaseChatModel:
        name = self._settings.gemini_fallback_model
        if not name:  # unreachable while ainvoke_structured only asks when one is configured; fail loudly rather than use the wrong model
            raise ConfigurationError()
        return self._build_client(name)

    def _build_client(self, model_name: str) -> BaseChatModel:
        from langchain_google_genai import ChatGoogleGenerativeAI  # imported lazily: keeps startup and tests light

        s = self._settings
        kwargs: dict[str, Any] = {
            "model": model_name,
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
            # Gemini constrains decoding with the schema; the Pydantic class stays the authority on what is ACCEPTED (see
            # `gemini_json_schema` and `ainvoke_structured`, which validates the returned dict against the full class).
            self._structured[schema] = self._get_model().with_structured_output(gemini_json_schema(schema), method="json_schema")
        return self._structured[schema]

    def _fallback_structured_for(self, schema: type[T]) -> Any:
        if schema not in self._fallback_structured:
            if self._fallback is None:
                self._fallback = self._fallback_factory()
            self._fallback_structured[schema] = self._fallback.with_structured_output(gemini_json_schema(schema), method="json_schema")
        return self._fallback_structured[schema]

    async def _attempt(self, chain: Any, variables: dict[str, Any]) -> Any:
        """ONE call to Gemini: wait for a free slot, call under a hard timeout, record what happened. No retry logic here."""
        queued = time.perf_counter()
        async with self._semaphore():  # released on success, failure and cancellation alike
            self._metrics.observe("gemini_queue_wait_seconds", time.perf_counter() - queued)
            self._budget.acquire()  # counts a call only now that it is really about to be made; raises (never retried) when the allowance is spent
            self._metrics.gauge_add("gemini_inflight", 1)
            started = time.perf_counter()
            try:
                async with asyncio.timeout(self._settings.gemini_timeout_seconds + _HARD_TIMEOUT_GRACE_SECONDS):
                    return await chain.ainvoke(variables, config={"callbacks": [self._usage]})
            except asyncio.CancelledError:
                raise  # never counted as a failure, never retried
            except BaseException as exc:
                self._metrics.inc("gemini_call_errors_total")
                if isinstance(exc, TimeoutError):
                    self._metrics.inc("gemini_timeouts_total")
                raise
            finally:
                self._metrics.gauge_add("gemini_inflight", -1)
                self._metrics.inc("gemini_calls_total")
                self._metrics.observe("gemini_call_seconds", time.perf_counter() - started)

    def _retrying(self) -> AsyncRetrying:
        """The one retry policy: transient faults only, exponential backoff with jitter, a hard attempt limit."""

        def before_sleep(rs: Any) -> None:
            self._metrics.inc("gemini_retries_total")
            log.warning(
                "transient Gemini failure; retrying (attempt %s of %s): %s",
                rs.attempt_number,
                self._settings.gemini_max_attempts,
                describe_failure(rs.outcome.exception(), *self._secrets()),
            )

        return AsyncRetrying(
            stop=stop_after_attempt(self._settings.gemini_max_attempts),
            wait=wait_exponential_jitter(initial=1.0, max=15.0, jitter=1.0),
            retry=retry_if_exception(is_transient),
            reraise=True,
            sleep=self._sleep,
            before_sleep=before_sleep,
        )

    def _fail(self, exc: BaseException) -> AdvisorError:
        """The provider boundary: every failure becomes a safe AdvisorError, details only in the log."""
        err = translate_error(exc, *self._secrets())
        log.error("Gemini call failed (%s): %s", err.code, describe_failure(exc, *self._secrets()))
        return err

    async def ainvoke_structured(self, prompt: ChatPromptTemplate, variables: dict[str, Any], schema: type[T]) -> T:
        """Run `prompt | model` with Gemini-native JSON-schema output and return the reply validated as `schema`. A transient fault is
        retried with backoff; if the primary model still fails and a fallback model is configured, one fallback sequence is tried.
        Raises an AdvisorError, never a raw provider exception. The returned object records which model answered.
        """
        model_used = self.model_name
        chain = prompt | self._structured_for(schema)  # LCEL: template -> Gemini (schema-constrained)
        try:
            result = await self._retrying()(self._attempt, chain, variables)
        except Exception as exc:  # noqa: BLE001 - the provider boundary, see _fail
            fallback = self.fallback_model_name
            # A second model is tried only when one is configured AND the primary failed on a transient fault after using its retries.
            # A permanent error (bad key, bad request, unknown model, invalid output) or one of our own refusals (a spent call budget) is
            # never a reason to switch: another model would fail the same way, or it would sidestep a limit that was meant to hold.
            if fallback is None or not is_transient(exc):
                raise self._fail(exc) from None
            self._metrics.inc("gemini_fallback_total")
            log.warning(
                "model %s still failing after its retries (%s); trying the fallback model %s",
                model_used,
                describe_failure(exc, *self._secrets()),
                fallback,
            )
            model_used = fallback
            try:
                result = await self._retrying()(self._attempt, prompt | self._fallback_structured_for(schema), variables)
            except Exception as fallback_exc:  # noqa: BLE001 - same boundary: nothing raw reaches the caller
                raise self._fail(fallback_exc) from None
        if result is None:  # LangChain can return None on a malformed tool call; never accept silently
            err = OutputValidationError()
            err.detail = "The model returned no structured object."
            raise err
        if isinstance(result, dict):
            try:
                result = schema.model_validate(result)
            except ValidationError as exc:
                raise translate_error(exc, *self._secrets()) from None
        if not isinstance(result, schema):
            raise OutputValidationError()
        result._model_used = model_used  # type: ignore[attr-defined]  # recorded so every result can say which model answered
        return result
