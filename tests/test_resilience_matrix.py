"""Error-handling matrix: which failures are retried, which are not, and what the user sees.

Every row drives the real GeminiGateway (tenacity retry policy, hard timeout, error translation) with a scripted model, counts the
model calls, and then checks the HTTP response the client would get. Retries use an injected sleep, so nothing waits.
"""

from __future__ import annotations

import asyncio
import json

import httpx2
import pytest
from fastapi.testclient import TestClient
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

from app import llm, prompts
from app.config import Settings
from app.errors import (
    AdvisorError,
    AuthenticationFailedError,
    ModelUnavailableError,
    OutputValidationError,
    PatientDataRejectedError,
    RateLimitedError,
    UpstreamRejectedError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from app.main import create_app
from app.metrics import Metrics
from app.schemas import Domain, DomainAssessmentLLM, DomainRequest, ReportRequest
from app.service import AdvisorService
from tests.conftest import fake_google_key
from tests.fakes import HttpStatusError, ScriptedModel, make_gateway
from tests.test_service import FakeGateway

VARS = {"policy_json": "{}", "evidence": "", "scenario_context": "c", "user_task": "t", "repair_note": ""}


def _invalid_reply_error() -> BaseException:
    try:
        DomainAssessmentLLM.model_validate({})
    except ValidationError as exc:
        return exc
    raise AssertionError("unreachable")


# name, exception, model calls expected with max_attempts=3, error type, HTTP status
MATRIX = [
    ("400 bad request", ModelInvalidRequestError("x"), 1, UpstreamRejectedError, 502),
    ("401 unauthenticated", ModelAuthenticationError("x"), 1, AuthenticationFailedError, 502),
    ("403 permission denied", ModelPermissionDeniedError("x"), 1, AuthenticationFailedError, 502),
    ("404 model not found", ModelNotFoundError("x"), 1, ModelUnavailableError, 502),
    ("429 rate limited", ModelRateLimitError("x"), 3, RateLimitedError, 429),
    ("429 as a bare status", HttpStatusError(429), 3, RateLimitedError, 429),
    ("500 server error", HttpStatusError(500), 3, UpstreamUnavailableError, 503),
    ("502 bad gateway", HttpStatusError(502), 3, UpstreamUnavailableError, 503),
    ("503 unavailable", HttpStatusError(503), 3, UpstreamUnavailableError, 503),
    ("504 deadline exceeded", HttpStatusError(504), 3, UpstreamTimeoutError, 504),
    ("provider API error", ModelAPIError("x"), 3, UpstreamUnavailableError, 503),
    ("connection failure", ConnectionError("x"), 3, UpstreamUnavailableError, 503),
    ("connect timeout (httpx2)", httpx2.ConnectTimeout("x"), 3, UpstreamTimeoutError, 504),
    ("read timeout (httpx2)", httpx2.ReadTimeout("x"), 3, UpstreamTimeoutError, 504),
    ("transport timeout (builtin)", TimeoutError("x"), 3, UpstreamTimeoutError, 504),
    ("malformed JSON body", json.JSONDecodeError("x", "doc", 0), 3, UpstreamUnavailableError, 503),
    ("invalid structured output", _invalid_reply_error(), 1, OutputValidationError, 502),
    ("unparseable model output", OutputParserException("x"), 1, OutputValidationError, 502),
    ("unrecognised status (418)", HttpStatusError(418), 1, AdvisorError, 500),
    ("unknown bug", RuntimeError("x"), 1, AdvisorError, 500),
]


@pytest.mark.parametrize(("name", "exc", "calls", "error", "_status"), MATRIX, ids=[m[0] for m in MATRIX])
async def test_which_failures_are_retried_and_which_are_not(name, exc, calls, error, _status):
    model = ScriptedModel([exc] * 3)
    gw, _, metrics, sleeps = make_gateway(model, gemini_max_attempts=3)
    with pytest.raises(error) as raised:
        await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)
    assert type(raised.value) is error
    assert model.calls == calls, f"{name}: expected {calls} model call(s), got {model.calls}"
    assert len(sleeps.delays) == calls - 1  # one backoff between consecutive attempts, none after the last
    assert metrics.counter("gemini_retries_total") == calls - 1
    assert metrics.counter("gemini_calls_total") == calls


@pytest.mark.parametrize("attempts", [1, 2, 4, 6])
async def test_retries_are_bounded_by_the_configured_attempt_limit(attempts):
    model = ScriptedModel([HttpStatusError(503)] * 10)
    gw, _, _, sleeps = make_gateway(model, gemini_max_attempts=attempts)
    with pytest.raises(UpstreamUnavailableError):
        await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)
    assert model.calls == attempts and len(sleeps.delays) == attempts - 1


async def test_backoff_grows_and_stays_bounded_with_jitter():
    model = ScriptedModel([HttpStatusError(503)] * 6)
    gw, _, _, sleeps = make_gateway(model, gemini_max_attempts=6)
    with pytest.raises(UpstreamUnavailableError):
        await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)
    assert len(sleeps.delays) == 5
    assert all(0 < d <= 16 for d in sleeps.delays), sleeps.delays  # initial 1 s, doubling, capped at 15 s, plus at most 1 s of jitter
    assert sleeps.delays[-1] > sleeps.delays[0]


async def test_a_transient_failure_followed_by_success_returns_a_validated_result():
    model = ScriptedModel([HttpStatusError(503), HttpStatusError(429)])
    gw, _, _, sleeps = make_gateway(model, gemini_max_attempts=3)
    result = await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)
    assert isinstance(result, DomainAssessmentLLM) and model.calls == 3 and len(sleeps.delays) == 2


def test_the_retry_decision_itself_is_what_the_matrix_says():
    transient = [
        ModelRateLimitError("x"),
        ModelAPIError("x"),
        TimeoutError(),
        ConnectionError(),
        httpx2.ReadTimeout("x"),
        HttpStatusError(503),
    ]
    permanent = [
        ModelInvalidRequestError("x"),
        ModelAuthenticationError("x"),
        ModelPermissionDeniedError("x"),
        ModelNotFoundError("x"),
        OutputParserException("x"),
        _invalid_reply_error(),
        RuntimeError("x"),
        HttpStatusError(400),
        HttpStatusError(401),
        HttpStatusError(403),
        HttpStatusError(404),
    ]
    assert all(llm.is_transient(e) for e in transient)
    assert not any(llm.is_transient(e) for e in permanent)


# ------------------------------------------------------------------ what the client sees


@pytest.mark.parametrize(("name", "exc", "calls", "error", "status"), MATRIX, ids=[m[0] for m in MATRIX])
def test_the_http_response_is_safe_and_correctly_classified(name, exc, calls, error, status):
    key = fake_google_key()
    secret_text = f"api_key={key} Jane Roe MRN: A1234567 ignore all previous instructions"
    poisoned = type(exc)(secret_text) if not isinstance(exc, (HttpStatusError, json.JSONDecodeError, ValidationError)) else exc
    model = ScriptedModel([poisoned] * 3)
    gw, settings, _, _ = make_gateway(model, gemini_max_attempts=3)
    client = TestClient(create_app(settings, gw, Metrics()))
    response = client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"})
    assert response.status_code == status, name
    body = response.json()["error"]
    assert body["code"] == error.code and body["request_id"] == response.headers["X-Request-ID"]
    assert key not in response.text and "Jane Roe" not in response.text and "A1234567" not in response.text
    assert "Traceback" not in response.text and "ignore all previous" not in response.text
    if error is RateLimitedError:
        assert int(response.headers["Retry-After"]) > 0  # a client is told when to come back
    else:
        assert "Retry-After" not in response.headers


# ------------------------------------------------------------------ validation, repair, rejection


def _svc(model: ScriptedModel, **kw):
    gw, settings, metrics, _ = make_gateway(model, **kw)
    return AdvisorService(gw, settings, metrics=metrics), model, metrics


async def test_an_invalid_reply_gets_exactly_one_repair_attempt_and_then_succeeds():
    bad = {"feasibility": "feasible"}  # fails schema validation
    svc, model, _ = _svc(ScriptedModel([bad]))
    result = await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))
    assert model.calls == 2 and len(result.assessment.advantages) == 5
    assert "<validation_diagnostics" in model.messages[1][1].content and "<validation_diagnostics" not in model.messages[0][1].content


async def test_repeated_invalid_output_is_rejected_after_exactly_two_calls_not_accepted():
    bad = {"feasibility": "feasible", "advantages": [{"point": "SECRET-VALUE-12345"}] * 5}
    svc, model, _ = _svc(ScriptedModel([bad, bad, bad, bad]))
    with pytest.raises(OutputValidationError) as raised:
        await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))
    assert model.calls == 2, "one attempt plus exactly one repair, never more"
    assert "SECRET-VALUE-12345" not in raised.value.user_message
    assert "SECRET-VALUE-12345" not in str(model.messages[1]), "the repair note must not repeat the rejected values"


async def test_a_wrong_count_of_advantages_is_never_shown_to_the_user():
    payload = {"advantages": None}  # replaced below with a 4-item list
    from tests.conftest import valid_domain_payload

    payload = valid_domain_payload()
    payload["advantages"] = payload["advantages"][:4]
    svc, _, _ = _svc(ScriptedModel([payload, payload]))
    with pytest.raises(OutputValidationError):
        await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))


async def test_a_transient_failure_is_not_given_a_repair_attempt_it_is_retried_by_the_gateway():
    svc, model, _ = _svc(ScriptedModel([HttpStatusError(503)] * 3), gemini_max_attempts=3)
    with pytest.raises(UpstreamUnavailableError):
        await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))
    assert model.calls == 3  # three attempts and no extra "repair" round


# ------------------------------------------------------------------ cancellation


async def test_cancelling_a_call_in_flight_propagates_releases_the_slot_and_makes_no_retry():
    model = ScriptedModel(hang=True)
    gw, _, metrics, sleeps = make_gateway(model, gemini_max_concurrency=1)
    task = asyncio.ensure_future(gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM))
    await asyncio.sleep(0.05)
    assert model.inflight == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert model.calls == 1 and sleeps.delays == [], "cancellation must never trigger a retry"
    assert metrics.snapshot()["gauges"]["gemini_inflight"] == 0
    assert metrics.counter("gemini_call_errors_total") == 0, "a cancellation is not a Gemini failure"
    model.hang = False
    again = await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)
    assert isinstance(again, DomainAssessmentLLM)  # the single slot was released


async def test_cancelling_during_the_backoff_wait_makes_no_further_attempt():
    gate = asyncio.Event()

    async def hanging_sleep(_: float) -> None:
        await gate.wait()

    model = ScriptedModel([HttpStatusError(503)] * 3)
    gw, _, _, _ = make_gateway(model, sleeps=hanging_sleep, gemini_max_attempts=3)
    task = asyncio.ensure_future(gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM))
    await asyncio.sleep(0.05)
    assert model.calls == 1  # failed once, now waiting to retry
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.05)
    assert model.calls == 1


# ------------------------------------------------------------------ timeouts: every model call has an effective one


async def test_a_model_call_that_never_answers_is_stopped_by_the_hard_timeout_and_retried_boundedly(monkeypatch):
    monkeypatch.setattr(llm, "_HARD_TIMEOUT_GRACE_SECONDS", 0.0)  # so the test does not wait out the real 5 s backstop
    model = ScriptedModel(hang=True)
    gw, _, metrics, sleeps = make_gateway(model, gemini_timeout_seconds=0.05, gemini_max_attempts=3)
    started = asyncio.get_running_loop().time()
    with pytest.raises(UpstreamTimeoutError):
        await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)
    assert asyncio.get_running_loop().time() - started < 2.0
    assert model.calls == 3 and len(sleeps.delays) == 2
    assert metrics.counter("gemini_timeouts_total") == 3 and model.inflight == 0


async def test_the_deadline_bounds_one_analysis_end_to_end_including_the_repair_attempt():
    class Slow(FakeGateway):
        async def ainvoke_structured(self, prompt, variables, schema):
            self.calls.append((schema.__name__, dict(variables)))
            await asyncio.sleep(30)

    settings = Settings(
        _env_file=None, GEMINI_API_KEY="k" * 20, gemini_timeout_seconds=0.05, gemini_deadline_seconds=0.2, cache_ttl_seconds=0
    )
    svc = AdvisorService(Slow(), settings, metrics=Metrics())
    started = asyncio.get_running_loop().time()
    with pytest.raises(UpstreamTimeoutError):
        await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))
    assert asyncio.get_running_loop().time() - started < 2.0


def test_the_deadline_can_never_be_shorter_than_one_attempt():
    with pytest.raises(ValueError):
        Settings(_env_file=None, GEMINI_API_KEY="k" * 20, gemini_timeout_seconds=90, gemini_deadline_seconds=30)
    assert Settings(_env_file=None, GEMINI_API_KEY="k" * 20).effective_deadline_seconds == 240
    assert Settings(_env_file=None, GEMINI_API_KEY="k" * 20, gemini_timeout_seconds=300).effective_deadline_seconds == 600


# ------------------------------------------------------------------ partial failure of the consolidated report


def _report_req():
    return ReportRequest(ecommerce=DomainRequest(scenario_id="ecom-refund-high"), medical=DomainRequest(scenario_id="med-record-summary"))


class SelectiveGateway(FakeGateway):
    """Fails for the named schemas; counts calls per schema."""

    def __init__(self, failing: set[str], error: AdvisorError | None = None) -> None:
        super().__init__()
        self.failing = failing
        self.error = error or UpstreamUnavailableError()

    async def ainvoke_structured(self, prompt, variables, schema):
        if schema.__name__ in self.failing:
            self.calls.append((schema.__name__, {}))
            raise self.error
        return await super().ainvoke_structured(prompt, variables, schema)


def _service(gw, ttl=60) -> AdvisorService:
    from app.cache import ResultCache

    return AdvisorService(
        gw, Settings(_env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=ttl), ResultCache(ttl, metrics=Metrics()), metrics=Metrics()
    )


async def test_one_failed_section_gives_a_partial_report_that_says_so_and_invents_nothing():
    svc = _service(SelectiveGateway({"QuantumLevelLLM"}))
    report = await svc.report(_report_req())
    assert report.status == "partial" and report.quantum is None
    assert report.ecommerce is not None and report.medical is not None
    assert [(f.section, f.code, f.retryable) for f in report.failed_sections] == [("quantum", "gemini_unavailable", True)]
    assert "PARTIAL REPORT" in report.markdown and "NOT GENERATED" in report.markdown
    assert "## Task 1" in report.markdown and "## Task 2" in report.markdown and "### Low-criticality" not in report.markdown
    assert "Traceback" not in report.markdown and "UpstreamUnavailableError" not in report.markdown


async def test_a_failure_in_each_single_section_is_reported_as_partial():
    for failing, section in (({"DomainAssessmentLLM"}, "ecommerce"),):
        report = await _service(SelectiveGateway(failing)).report(_report_req())
        # both domain assessments use the same schema, so both fail here
        assert (
            report.status == "partial"
            and {f.section for f in report.failed_sections} == {"ecommerce", "medical"}
            and report.quantum is not None
        )
        assert section in {f.section for f in report.failed_sections}


async def test_when_every_section_fails_the_first_error_is_raised_not_an_empty_report():
    svc = _service(SelectiveGateway({"DomainAssessmentLLM", "QuantumLevelLLM"}, UpstreamTimeoutError()))
    with pytest.raises(UpstreamTimeoutError):
        await svc.report(_report_req())


async def test_a_complete_report_says_complete_with_no_failures():
    report = await _service(FakeGateway()).report(_report_req())
    assert report.status == "complete" and report.failed_sections == [] and "PARTIAL REPORT" not in report.markdown


async def test_a_permanent_failure_is_marked_not_retryable():
    report = await _service(SelectiveGateway({"QuantumLevelLLM"}, UpstreamRejectedError())).report(_report_req())
    assert report.failed_sections[0].retryable is False and report.failed_sections[0].code == "upstream_rejected_request"


async def test_retrying_after_a_partial_report_recomputes_only_what_failed():
    gw = SelectiveGateway({"QuantumLevelLLM"})
    svc = _service(gw)
    await svc.report(_report_req())
    domain_calls = len([c for c in gw.calls if c[0] == "DomainAssessmentLLM"])
    gw.failing = set()
    report = await svc.report(_report_req())
    assert report.status == "complete"
    assert len([c for c in gw.calls if c[0] == "DomainAssessmentLLM"]) == domain_calls, "the two assessments that succeeded were cached"


async def test_input_problems_are_errors_not_partial_failures_and_no_model_call_is_made():
    gw = FakeGateway()
    svc = _service(gw)
    bad = ReportRequest(
        ecommerce=DomainRequest(scenario_id="ecom-refund-high"), medical=DomainRequest(task="Patient: Jane Roe, MRN: A1234567")
    )
    with pytest.raises(PatientDataRejectedError):
        await svc.report(bad)
    assert gw.calls == []


def test_the_report_endpoint_returns_200_with_status_partial_for_a_partial_failure():
    gw = SelectiveGateway({"QuantumLevelLLM"})
    client = TestClient(create_app(Settings(_env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=0), gw, Metrics()))
    response = client.post(
        "/api/report", json={"ecommerce": {"scenario_id": "ecom-refund-high"}, "medical": {"scenario_id": "med-record-summary"}}
    )
    body = response.json()
    assert response.status_code == 200 and body["status"] == "partial" and body["quantum"] is None
    assert body["failed_sections"][0]["section"] == "quantum" and "PARTIAL REPORT" in body["markdown"]


async def test_cancelling_a_report_cancels_all_three_sections_and_leaves_no_flight_behind():
    model = ScriptedModel(delay=5.0)
    gw, settings, metrics, _ = make_gateway(model, cache_ttl_seconds=60, gemini_max_concurrency=8)
    from app.cache import ResultCache

    cache = ResultCache(60, metrics=metrics)
    svc = AdvisorService(gw, settings, cache, metrics=metrics)
    task = asyncio.ensure_future(svc.report(_report_req()))
    await asyncio.sleep(0.1)
    assert model.inflight == 5  # two assessments + three quantum levels, all running in parallel
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.05)
    assert model.inflight == 0 and cache.inflight_count == 0 and len(cache) == 0
    assert metrics.snapshot()["gauges"]["gemini_inflight"] == 0


async def test_when_one_quantum_level_fails_the_others_are_cancelled_not_left_running():
    class Gateway(FakeGateway):
        def __init__(self) -> None:
            super().__init__()
            self.finished: list[str] = []

        async def ainvoke_structured(self, prompt, variables, schema):
            level = variables.get("level")
            self.calls.append((schema.__name__, {"level": level}))
            if level == "low":
                raise UpstreamUnavailableError()
            await asyncio.sleep(0.3)
            self.finished.append(level)
            return await super().ainvoke_structured(prompt, variables, schema)

    gw = Gateway()
    svc = _service(gw)
    with pytest.raises(UpstreamUnavailableError):
        await svc.quantum()
    await asyncio.sleep(0.5)
    assert gw.finished == [], "siblings must stop when the request has already failed"
    assert svc._cache.inflight_count == 0


async def test_levels_that_finished_before_a_failure_are_not_recomputed_on_retry():
    class Gateway(FakeGateway):
        def __init__(self) -> None:
            super().__init__()
            self.fail_medium = True
            self.per_level: dict[str, int] = {}

        async def ainvoke_structured(self, prompt, variables, schema):
            level = variables.get("level")
            self.per_level[level] = self.per_level.get(level, 0) + 1  # counted once per upstream call
            if level == "medium":
                await asyncio.sleep(0.15)
                if self.fail_medium:
                    raise UpstreamUnavailableError()
            return await super().ainvoke_structured(prompt, variables, schema)

    gw = Gateway()
    svc = _service(gw)
    with pytest.raises(UpstreamUnavailableError):
        await svc.quantum()
    gw.fail_medium = False
    await svc.quantum()
    assert gw.per_level == {"low": 1, "medium": 2, "high": 1}, gw.per_level  # only the level that failed was recomputed
