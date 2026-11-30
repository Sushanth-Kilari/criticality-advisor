"""pytest plugin used by scripts/mutation_check.py: applies ONE deliberate defect (chosen by the MUT environment variable) so the
test suite can be shown to notice it. It is never imported by the application or by a normal test run."""

from __future__ import annotations

import asyncio
import os

MUT = os.environ.get("MUT", "")

if MUT == "oversight_unenforced":
    import app.policy as p

    p.MEDICAL_PROHIBITED_STEMS = ()
elif MUT == "cache_result_not_stored":
    from app.cache import ResultCache

    ResultCache._put = lambda self, key, value: None
elif MUT == "cache_never_cancels_unwatched_flights":
    import app.cache as c

    async def leaky(self, key, factory):
        # the real get_or_compute, except that the last waiter leaving does NOT cancel the flight
        hit, value = self._get(key)
        if hit:
            return value
        flight = self._inflight.get(key)
        if flight is None:
            task = asyncio.ensure_future(factory())
            flight = c._Flight(task)
            self._inflight[key] = flight
            task.add_done_callback(lambda t, k=key, f=flight: self._finished(k, f, t))
        return await asyncio.shield(flight.task)

    c.ResultCache.get_or_compute = leaky
elif MUT == "no_concurrency_limit":
    import app.llm as llm

    llm.GeminiGateway._semaphore = lambda self: asyncio.Semaphore(10**6)
elif MUT == "retry_everything":
    import app.llm as llm

    llm.is_transient = lambda exc: True
elif MUT == "retry_nothing":
    import app.llm as llm

    llm.is_transient = lambda exc: False
elif MUT == "no_deadline":
    from app.config import Settings

    Settings.effective_deadline_seconds = property(lambda self: 10**6)
elif MUT == "no_retry_after":
    import app.errors as e

    e.RateLimitedError.__init__ = lambda self, user_message=None, retry_after=None: e.AdvisorError.__init__(self, user_message)
elif MUT == "ceiling_not_enforced":
    import app.safety as s
    import app.service as svc

    def weak(assessment, policy):
        return assessment, assessment.recommended_automation_level, False, []

    s.enforce_policy = weak
    svc.safety.enforce_policy = weak
elif MUT == "400_blamed_on_user":
    from langchain_core.exceptions import ModelInvalidRequestError

    import app.llm as llm
    from app.errors import InvalidInputError

    real_translate = llm.translate_error

    def wrong(exc, *secrets):
        if isinstance(exc, ModelInvalidRequestError):
            return InvalidInputError("Try a shorter input.")
        return real_translate(exc, *secrets)

    llm.translate_error = wrong
elif MUT == "siblings_keep_running":
    import app.service as svc

    async def plain_gather(*aws):
        return list(await asyncio.gather(*aws))

    svc.gather_failfast = plain_gather
elif MUT == "partial_report_hidden":
    import app.service as svc

    original = svc.AdvisorService.report

    async def report(self, req):
        result = await original(self, req)
        return result.model_copy(update={"status": "complete", "failed_sections": []})

    svc.AdvisorService.report = report
elif MUT == "key_logged_raw":
    import app.main as m

    m.SecretScrubFilter.filter = lambda self, record: True
elif MUT == "no_request_id_header":
    import app.observability as o

    o.new_request_id = lambda inbound: "-"
elif MUT == "classifier_fail_open":
    import app.classify as c

    _infer = c.infer_factors
    c.infer_factors = lambda *a, **k: _infer(*a, **{**k, "custom": False})
elif MUT == "token_not_checked":
    import app.main as m

    m.hmac.compare_digest = lambda a, b: True
elif MUT == "no_call_budget":
    from app.budget import CallBudget

    CallBudget.acquire = lambda self: None
elif MUT == "our_errors_retried":
    import app.llm as llm

    llm.AdvisorError = ()  # the guard "our own errors are never transient" no longer matches anything
elif MUT == "access_log_unfiltered":
    import app.observability as o

    o.AccessLogQueryFilter.filter = lambda self, record: True
