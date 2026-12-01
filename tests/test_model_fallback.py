"""The optional fallback model (GEMINI_FALLBACK_MODEL): when it is used, when it must NOT be, and that every result names the model that answered.

Every test drives the real GeminiGateway (retry policy, budget, hard timeout, error translation) with scripted models, so the rules are
checked where they live. The rules:
  * off by default;
  * tried only after the primary used its retries on a TRANSIENT fault (429, 5xx, timeout, connection failure, garbled body);
  * never for a permanent error (bad key, bad request, unknown model, invalid output) or for our own refusals (a spent call budget);
  * bounded: same attempt limit, one switch, same call budget, concurrency cap and end-to-end deadline;
  * honest: the result says which model answered, also when it comes from the cache.
"""

from __future__ import annotations

import json

import httpx2
import pytest
from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelInvalidRequestError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    OutputParserException,
)
from pydantic import ValidationError

from app import prompts
from app.cache import ResultCache
from app.config import Settings
from app.errors import (
    AdvisorError,
    AuthenticationFailedError,
    CallBudgetExhaustedError,
    ModelUnavailableError,
    OutputValidationError,
    RateLimitedError,
    UpstreamRejectedError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from app.llm import GeminiGateway
from app.metrics import Metrics
from app.schemas import Domain, DomainAssessmentLLM, DomainRequest, QuantumLevelLLM
from app.service import AdvisorService
from tests.fakes import HttpStatusError, ScriptedModel, make_gateway

VARS = {"policy_json": "{}", "evidence": "", "scenario_context": "c", "user_task": "t", "repair_note": ""}
PROMPT = prompts.domain_prompt(Domain.ECOMMERCE)


async def _call(gw):
    return await gw.ainvoke_structured(PROMPT, VARS, DomainAssessmentLLM)


# ------------------------------------------------------------------ used after the primary's retries on a transient fault

TRANSIENT = [
    ("429", lambda: ModelRateLimitError("x")),
    ("429 as a bare status", lambda: HttpStatusError(429)),
    ("500", lambda: HttpStatusError(500)),
    ("503", lambda: HttpStatusError(503)),
    ("504", lambda: HttpStatusError(504)),
    ("provider API error", lambda: ModelAPIError("x")),
    ("connection failure", lambda: ConnectionError("x")),
    ("read timeout (httpx2)", lambda: httpx2.ReadTimeout("x")),
    ("builtin timeout", lambda: TimeoutError("x")),
    ("malformed body", lambda: json.JSONDecodeError("x", "doc", 0)),
]


@pytest.mark.parametrize(("name", "make"), TRANSIENT, ids=[t[0] for t in TRANSIENT])
async def test_a_transient_failure_that_outlasts_the_primarys_retries_is_answered_by_the_fallback(name, make):
    primary, fallback = ScriptedModel([make() for _ in range(3)]), ScriptedModel()
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3)
    result = await _call(gw)
    assert isinstance(result, DomainAssessmentLLM) and result._model_used == "gemini-backup"
    assert primary.calls == 3 and fallback.calls == 1
    assert metrics.counter("gemini_fallback_total") == 1
    assert metrics.counter("gemini_calls_total") == 4, "every call to either model is counted"


async def test_the_primary_is_preferred_when_it_answers_and_the_fallback_is_never_touched():
    primary, fallback = ScriptedModel(), ScriptedModel()
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback)
    result = await _call(gw)
    assert result._model_used == "gemini-test" and fallback.calls == 0 and metrics.counter("gemini_fallback_total") == 0


async def test_a_primary_that_recovers_within_its_retries_does_not_trigger_the_fallback():
    primary, fallback = ScriptedModel([HttpStatusError(503), HttpStatusError(503)]), ScriptedModel()
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3)
    result = await _call(gw)
    assert result._model_used == "gemini-test" and primary.calls == 3 and fallback.calls == 0
    assert metrics.counter("gemini_fallback_total") == 0


# ------------------------------------------------------------------ never for a permanent error


def _invalid_reply_error() -> BaseException:
    try:
        DomainAssessmentLLM.model_validate({})
    except ValidationError as exc:
        return exc
    raise AssertionError("unreachable")


PERMANENT = [
    ("400", ModelInvalidRequestError("x"), UpstreamRejectedError),
    ("401", ModelAuthenticationError("x"), AuthenticationFailedError),
    ("403", ModelPermissionDeniedError("x"), AuthenticationFailedError),
    ("404", ModelNotFoundError("x"), ModelUnavailableError),
    ("invalid structured output", _invalid_reply_error(), OutputValidationError),
    ("unparseable output", OutputParserException("x"), OutputValidationError),
]


@pytest.mark.parametrize(("name", "exc", "error"), PERMANENT, ids=[p[0] for p in PERMANENT])
async def test_a_permanent_error_is_never_a_reason_to_switch_models(name, exc, error):
    primary, fallback = ScriptedModel([exc] * 3), ScriptedModel()
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3)
    with pytest.raises(error):
        await _call(gw)
    assert primary.calls == 1 and fallback.calls == 0 and metrics.counter("gemini_fallback_total") == 0


async def test_a_reply_that_fails_validation_is_not_sent_to_the_fallback():
    primary, fallback = ScriptedModel([{}]), ScriptedModel()  # a reply that is JSON but not the schema
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback)
    with pytest.raises(OutputValidationError):
        await _call(gw)
    assert fallback.calls == 0 and metrics.counter("gemini_fallback_total") == 0


async def test_an_unrecognised_error_is_not_sent_to_the_fallback():
    primary, fallback = ScriptedModel([RuntimeError("x")]), ScriptedModel()
    gw, _, _, _ = make_gateway(primary, fallback=fallback)
    with pytest.raises(AdvisorError) as raised:
        await _call(gw)
    assert raised.value.code == "internal_error" and fallback.calls == 0


# ------------------------------------------------------------------ the fallback never sidesteps a limit


async def test_a_spent_call_budget_is_not_sidestepped_by_switching_models():
    primary, fallback = ScriptedModel([HttpStatusError(503)] * 5), ScriptedModel()
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3, gemini_max_calls_per_hour=3)
    with pytest.raises(CallBudgetExhaustedError):
        await _call(gw)  # three primary attempts spend the whole budget; the fallback's attempt is refused before any model call
    assert primary.calls == 3 and fallback.calls == 0
    assert metrics.counter("gemini_fallback_total") == 1, "the switch was attempted, the budget stopped it"


async def test_a_budget_already_spent_at_the_start_never_reaches_either_model():
    primary, fallback = ScriptedModel(), ScriptedModel()
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback, gemini_max_calls_per_hour=1)
    await _call(gw)
    with pytest.raises(CallBudgetExhaustedError):
        await _call(gw)
    assert primary.calls == 1 and fallback.calls == 0 and metrics.counter("gemini_fallback_total") == 0


async def test_the_fallback_has_the_same_attempt_limit_as_the_primary():
    primary, fallback = ScriptedModel([HttpStatusError(503)] * 9), ScriptedModel([HttpStatusError(503)] * 9)
    gw, _, metrics, sleeps = make_gateway(primary, fallback=fallback, gemini_max_attempts=2)
    with pytest.raises(UpstreamUnavailableError):
        await _call(gw)
    assert primary.calls == 2 and fallback.calls == 2, "one switch only, each model bounded by GEMINI_MAX_ATTEMPTS"
    assert metrics.counter("gemini_fallback_total") == 1 and metrics.counter("gemini_calls_total") == 4
    assert len(sleeps.delays) == 2  # one backoff per model: never a wait after the last attempt


async def test_when_both_models_fail_the_user_gets_a_safe_error_with_no_provider_text():
    secret_text = "internal https://x/?key=AIzaSyFAKEFAKEFAKEFAKEFAKEFAKE0123456 at C:\\Users\\secret\\path.py"
    primary, fallback = ScriptedModel([HttpStatusError(503)] * 3), ScriptedModel([ModelRateLimitError(secret_text)] * 3)
    gw, _, _, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3)
    with pytest.raises(RateLimitedError) as raised:
        await _call(gw)
    assert secret_text not in raised.value.user_message and "AIza" not in raised.value.user_message


async def test_the_fallback_cannot_outlive_the_end_to_end_deadline():
    primary, fallback = ScriptedModel([HttpStatusError(503)] * 3), ScriptedModel(hang=True)
    gw, settings, _, _ = make_gateway(
        primary, fallback=fallback, gemini_max_attempts=3, gemini_timeout_seconds=1, gemini_deadline_seconds=1
    )
    svc = AdvisorService(gw, settings, ResultCache(0))
    with pytest.raises(UpstreamTimeoutError):
        await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-order-status"))
    assert fallback.inflight == 0, "the hung fallback call was cancelled with the analysis, not left running"


# ------------------------------------------------------------------ off by default, and what the setting accepts


async def test_without_the_setting_nothing_changes():
    primary = ScriptedModel([HttpStatusError(503)] * 3)
    gw, settings, metrics, _ = make_gateway(primary, gemini_max_attempts=3)
    assert settings.gemini_fallback_model is None and gw.fallback_model_name is None
    with pytest.raises(UpstreamUnavailableError):
        await _call(gw)
    assert primary.calls == 3 and metrics.counter("gemini_fallback_total") == 0


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, GEMINI_API_KEY="test-key-not-real-0123456789", **kw)


def test_the_setting_is_read_from_GEMINI_FALLBACK_MODEL_and_blank_means_off():
    assert _settings(GEMINI_FALLBACK_MODEL="gemini-3.5-flash-lite").gemini_fallback_model == "gemini-3.5-flash-lite"
    assert _settings(GEMINI_FALLBACK_MODEL="  ").gemini_fallback_model is None
    assert _settings().gemini_fallback_model is None


@pytest.mark.parametrize("bad", ["gemini-3.6-flash", "GEMINI-3.6-FLASH", " gemini-3.6-flash ", "has space", "semi;colon", "-leading", "x"])
def test_a_fallback_that_repeats_the_primary_or_is_not_a_plausible_model_id_is_refused(bad):
    with pytest.raises(ValidationError):
        _settings(GEMINI_MODEL="gemini-3.6-flash", GEMINI_FALLBACK_MODEL=bad)


def test_the_default_clients_are_built_for_the_right_model_ids_without_any_network():
    gw = GeminiGateway(_settings(GEMINI_MODEL="gemini-primary", GEMINI_FALLBACK_MODEL="gemini-backup"), metrics=Metrics())
    assert "gemini-primary" in str(gw._default_factory().model)
    assert "gemini-backup" in str(gw._default_fallback_factory().model)


# ------------------------------------------------------------------ every result names the model that answered


async def test_the_service_names_the_fallback_as_the_model_that_answered():
    primary, fallback = ScriptedModel([HttpStatusError(503)] * 3), ScriptedModel()
    gw, settings, _, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3)
    result = await AdvisorService(gw, settings, ResultCache(0)).assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-order-status"))
    assert result.model == "gemini-backup"


async def test_the_service_names_the_primary_when_it_answers():
    gw, settings, _, _ = make_gateway(ScriptedModel(), fallback=ScriptedModel())
    result = await AdvisorService(gw, settings, ResultCache(0)).assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-order-status"))
    assert result.model == "gemini-test"


async def test_a_cached_fallback_answer_still_names_the_fallback():
    primary, fallback = ScriptedModel([HttpStatusError(503)] * 3), ScriptedModel()
    gw, settings, _, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3)
    svc = AdvisorService(gw, settings, ResultCache(60))
    req = DomainRequest(scenario_id="ecom-order-status")
    first, second = await svc.assess(Domain.ECOMMERCE, req), await svc.assess(Domain.ECOMMERCE, req)
    assert first.model == second.model == "gemini-backup"
    assert primary.calls == 3 and fallback.calls == 1, "the second answer came from the cache: no further model call"


async def test_a_task_answered_partly_by_each_model_lists_both():
    primary, fallback = ScriptedModel([HttpStatusError(503), None, None]), ScriptedModel()
    gw, settings, _, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=1)
    result = await AdvisorService(gw, settings, ResultCache(0)).quantum()
    assert set(result.model.split(", ")) == {"gemini-test", "gemini-backup"} and len(result.levels) == 3
    assert primary.titles.count(QuantumLevelLLM.__name__) == 3 and fallback.titles == [QuantumLevelLLM.__name__]


async def test_a_cache_handed_to_the_service_is_the_one_it_uses_even_while_it_is_empty():
    """Found by the cached-fallback test: `cache or ResultCache(...)` threw away an empty cache because ResultCache defines __len__."""
    gw, settings, _, _ = make_gateway(ScriptedModel())
    mine = ResultCache(60)
    assert len(mine) == 0
    assert AdvisorService(gw, settings, mine)._cache is mine


async def test_the_fallback_counter_is_in_the_metrics_snapshot():
    primary, fallback = ScriptedModel([HttpStatusError(503)] * 3), ScriptedModel()
    gw, _, metrics, _ = make_gateway(primary, fallback=fallback, gemini_max_attempts=3)
    await _call(gw)
    assert metrics.snapshot()["counters"]["gemini_fallback_total"] == 1
