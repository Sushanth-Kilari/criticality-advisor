"""Application service: ties the deterministic engine to Gemini.

Flow for a domain assessment:
  resolve (scenario or sanitised text) -> deterministic policy -> Gemini (explains, within the policy)
  -> schema + citation validation (one repair attempt) -> policy enforcement on the output -> result.
The model can never change the policy; it can only explain it and tailor the analysis.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from app import classify, medical_input, policy, prompts, safety
from app.cache import ResultCache
from app.config import Settings
from app.errors import AdvisorError, InvalidInputError, OutputValidationError, PatientDataRejectedError, UpstreamTimeoutError
from app.llm import ModelGateway
from app.metrics import Metrics
from app.metrics import metrics as default_metrics
from app.report import build_report
from app.scenarios import QUANTUM_LEVEL_TASKS, get_scenario
from app.schemas import (
    ClinicalTier,
    ConsolidatedReport,
    Criticality,
    Domain,
    DomainAssessmentLLM,
    DomainAssessmentResult,
    DomainRequest,
    FailedSection,
    PolicyDecision,
    QuantumAnswerLLM,
    QuantumAnswerResult,
    QuantumLevelLLM,
    QuantumLevelResult,
    QuantumResult,
    ReportRequest,
    RiskFactors,
    cited_source_ids,
)
from app.sources import resolve

log = logging.getLogger("advisor.service")

_POLICY_FIELDS = {
    "criticality",
    "clinical_tier",
    "max_automation_level",
    "proposed_automation_level",
    "proposed_exceeds_ceiling",
    "autonomous_execution_permitted",
    "human_approval_required",
    "dual_approval_required",
    "approval_roles",
    "prohibited_autonomous_actions",
    "triggers",
    "factors",
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class ResolvedTask:
    """A request after validation: the catalogue scenario (if any), the trusted context given to the model, the sanitised untrusted text,
    the risk factors (never lower than the scenario's floor), the clinical tier, and notes explaining what was changed.
    """

    domain: Domain
    scenario_id: str | None
    title: str
    context: str  # trusted description given to the model
    user_text: str  # sanitised + redacted untrusted text ("" if none)
    factors: RiskFactors
    tier: ClinicalTier
    notes: list[str]


_RETRYABLE_CODES = frozenset({"gemini_unavailable", "gemini_timeout", "rate_limited", "call_budget_exhausted", "invalid_model_output"})


async def gather_failfast(*awaitables: Awaitable):
    """Run awaitables concurrently; if ONE fails (or the caller is cancelled), cancel the others and wait for them to stop.

    `asyncio.gather` alone leaves the siblings running after the first failure, so their model calls would carry on and be paid for
    although the request has already failed. Cancelling them also frees their concurrency slots at once.
    """
    tasks = [asyncio.ensure_future(a) for a in awaitables]
    try:
        return list(await asyncio.gather(*tasks))
    except BaseException:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


class AdvisorService:
    """Orchestrates one analysis: validate and sanitise the input, compute the deterministic policy, call Gemini inside it (one repair
    attempt, an end-to-end deadline, a result cache), then validate the reply and cap it at the policy ceiling.
    """

    def __init__(self, gateway: ModelGateway, settings: Settings, cache: ResultCache | None = None, metrics: Metrics | None = None) -> None:
        self._gw = gateway
        self._settings = settings
        self._metrics = metrics or default_metrics
        # `is not None`, not `or`: ResultCache defines __len__, so an EMPTY cache is falsy and would be silently replaced by a new one
        self._cache = cache if cache is not None else ResultCache(settings.cache_ttl_seconds, metrics=self._metrics)

    @contextlib.contextmanager
    def _timed(self, series: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            self._metrics.observe(series, time.perf_counter() - started)

    # ------------------------------------------------------------------ input -> policy (no LLM)

    def _server_secrets(self) -> tuple[str, ...]:
        k = self._settings.gemini_api_key
        return (k.get_secret_value(),) if k else ()

    def _prepare_untrusted(self, raw: str, field: str, domain: Domain | None = None) -> tuple[str, list[str]]:
        """The single path every piece of untrusted text takes before it can reach a model or a response."""
        text = safety.sanitize_text(raw, self._settings.max_input_chars, field=field)
        if domain == Domain.MEDICAL:
            # Hard stop BEFORE any model call: patient-identifying / patient-record-style text is rejected, not redacted.
            reasons = medical_input.find_patient_data(text)
            if reasons:
                raise PatientDataRejectedError(reasons)
        notes: list[str] = []
        flags = safety.detect_injection(text)
        if flags:
            notes.append(
                "Your text contained patterns that look like attempts to change the assistant's rules "
                f"({', '.join(flags)}). It was treated as plain data and has no effect on the safety policy."
            )
        scrubbed = safety.scrub_secrets(text, *self._server_secrets())
        if scrubbed != text:
            notes.append("Secret-like strings (for example API keys) were removed before analysis. Never paste credentials into this tool.")
            text = scrubbed
        text, counts = safety.redact_pii(text)
        if counts:
            notes.append(f"{sum(counts.values())} identifier-like string(s) ({', '.join(sorted(counts))}) were redacted before analysis.")
        return text, notes

    def resolve_task(self, domain: Domain, req: DomainRequest) -> ResolvedTask:
        """Validate a request and turn it into a ResolvedTask. Raises InvalidInputError (unknown scenario, empty task) or
        PatientDataRejectedError (medical text that looks patient-identifying) before any model call. User text can only raise the
        risk factors, never lower them.
        """
        notes: list[str] = []
        scenario = None
        if req.scenario_id:
            scenario = get_scenario(req.scenario_id, domain)
            if scenario is None:
                raise InvalidInputError("Unknown scenario for this module. Pick one from the list or describe a custom task.")

        if scenario is None and not (req.task and req.task.strip()):
            raise InvalidInputError("The task description is empty. Pick a scenario or describe a task.")

        user_text = ""
        if req.task and req.task.strip():
            user_text, prep_notes = self._prepare_untrusted(req.task, "task description", domain)
            notes += prep_notes

        if scenario is not None:
            floor, tier = scenario.factors, scenario.tier
            title, context = scenario.title, scenario.description
            if user_text:  # extra context supplied alongside a catalogue scenario
                inferred, inferred_tier, inote = classify.infer_factors(domain, user_text, default_tier=tier)
                floor = classify.merge_with_floor(floor, inferred)
                notes += inote
                tier = max(tier, inferred_tier, key=_tier_rank) if domain == Domain.MEDICAL else tier
        else:
            floor, tier, inote = classify.infer_factors(domain, user_text, custom=True)
            notes += inote
            title = "Custom task"
            context = "A custom task described by the user (see the untrusted input below)."

        factors = classify.merge_with_floor(req.factors, floor)
        if req.factors is not None and factors != req.factors:
            notes.append(
                "Some adjusted factors were raised to the minimum implied by the task: the engine will not lower consequence factors."
            )
        return ResolvedTask(domain, scenario.id if scenario else None, title, context, user_text, factors, tier, notes)

    def evaluate_policy(self, domain: Domain, req: DomainRequest) -> tuple[ResolvedTask, PolicyDecision]:
        """Resolve the request and compute its deterministic policy decision, without calling any model."""
        rt = self.resolve_task(domain, req)
        return rt, policy.evaluate(domain, rt.factors, rt.tier)

    # ------------------------------------------------------------------ Gemini calls

    async def _structured(self, prompt, variables: dict, schema):
        """Call Gemini; on a validation failure make exactly one repair attempt, then give up.

        The whole thing (queue wait, every attempt and backoff, the repair attempt) runs inside ONE deadline. A bare TimeoutError can
        only be that deadline: the gateway turns its own per-attempt timeouts into UpstreamTimeoutError before they get here.
        """
        variables = {"repair_note": "", **variables}
        try:
            async with asyncio.timeout(self._settings.effective_deadline_seconds):
                try:
                    return await self._gw.ainvoke_structured(prompt, variables, schema)
                except OutputValidationError as first:
                    log.warning("model output failed validation; one repair attempt")
                    variables["repair_note"] = prompts.repair_note(first.detail or "The answer did not match the required schema.")
                    return await self._gw.ainvoke_structured(prompt, variables, schema)
        except TimeoutError:
            log.error("analysis exceeded its %.0f s deadline", self._settings.effective_deadline_seconds)
            raise UpstreamTimeoutError() from None

    def _answered_by(self, *replies: object) -> str:
        """The model(s) that actually produced these replies: the gateway records it on each reply, so a fallback is never presented as the
        primary model. Replies from a stand-in gateway carry no record, so the gateway's own model name is used."""
        names: list[str] = []
        for reply in replies:
            name = getattr(reply, "_model_used", None) or self._gw.model_name
            if name not in names:
                names.append(name)
        return ", ".join(names)

    def _key(self, *parts: object) -> str:
        raw = json.dumps([prompts.PROMPT_VERSION, self._gw.model_name, *parts], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()

    async def assess(self, domain: Domain, req: DomainRequest) -> DomainAssessmentResult:
        """Task 1 or Task 2: the policy first, then Gemini's analysis inside it, then validation and the ceiling enforced in code.
        Returns the analysis with the final automation level and the model that answered.
        """
        with self._timed("task_seconds_assess"):
            return await self._assess(domain, req)

    async def _assess(self, domain: Domain, req: DomainRequest) -> DomainAssessmentResult:
        started = time.monotonic()
        rt, pol = self.evaluate_policy(domain, req)
        policy_json = pol.model_dump_json(include=_POLICY_FIELDS, indent=1)
        variables = {
            "policy_json": policy_json,
            "evidence": prompts.domain_evidence(domain),
            "scenario_context": rt.context,
            "user_task": rt.user_text or "(none: use the scenario context above)",
        }
        key = self._key("domain", domain.value, rt.scenario_id, rt.user_text, policy_json)

        async def call() -> DomainAssessmentLLM:
            return await self._structured(prompts.domain_prompt(domain), variables, DomainAssessmentLLM)

        raw = await self._cache.get_or_compute(key, call)
        fixed, final_level, overridden, enforce_notes = safety.enforce_policy(raw, pol)
        log.info(
            "assessed domain=%s scenario=%s criticality=%s level=%s overridden=%s ms=%d",
            domain.value,
            rt.scenario_id or "custom",
            pol.criticality.value,
            final_level.value,
            overridden,
            int((time.monotonic() - started) * 1000),
        )
        return DomainAssessmentResult(
            domain=domain,
            scenario_id=rt.scenario_id,
            scenario_title=rt.title,
            task_shown=rt.user_text or rt.context,
            policy=pol,
            assessment=fixed,
            final_automation_level=final_level,
            level_overridden=overridden,
            safety_notes=[*rt.notes, *enforce_notes],
            sources=resolve(cited_source_ids(fixed)),
            model=self._answered_by(raw),
            generated_at=_now(),
        )

    async def _quantum_level(self, level: str) -> QuantumLevelResult:
        """One level, cached on its own: if another level fails, a retry recomputes only what is missing."""
        tasks = QUANTUM_LEVEL_TASKS[level]
        variables = {"evidence": prompts.quantum_evidence(), "level": level, "example_tasks": "\n".join(f"- {t}" for t in tasks)}

        async def call() -> QuantumLevelLLM:
            return await self._structured(prompts.quantum_level_prompt(), variables, QuantumLevelLLM)

        analysis = await self._cache.get_or_compute(self._key("quantum-level", level), call)
        ids = [i for c in analysis.comparisons for i in c.source_ids]
        return QuantumLevelResult(level=Criticality(level), example_tasks=tasks, analysis=analysis, sources=resolve(ids))

    async def quantum(self) -> QuantumResult:
        """Task 3: the low, medium and high criticality levels in parallel, each cached on its own; if one fails the others are
        cancelled.
        """
        with self._timed("task_seconds_quantum"):
            levels = await gather_failfast(*(self._quantum_level(lv) for lv in ("low", "medium", "high")))
            model = self._answered_by(*(lv.analysis for lv in levels))
            return QuantumResult(levels=levels, conclusion=quantum_conclusion(levels), model=model, generated_at=_now())

    async def ask_quantum(self, question: str) -> QuantumAnswerResult:
        """Task 3 fact-checker: answer a question about quantum computing and judge the claim in it (accurate, partly accurate,
        misleading or exaggerated, or unanswerable).
        """
        with self._timed("task_seconds_ask"):
            return await self._ask_quantum(question)

    async def _ask_quantum(self, question: str) -> QuantumAnswerResult:
        shown, notes = self._prepare_untrusted(question, "question")
        variables = {"evidence": prompts.quantum_evidence(), "question": shown}

        async def call() -> QuantumAnswerLLM:
            return await self._structured(prompts.quantum_ask_prompt(), variables, QuantumAnswerLLM)

        answer = await self._cache.get_or_compute(self._key("ask", shown), call)
        return QuantumAnswerResult(
            question_shown=shown,
            answer=answer,
            sources=resolve(answer.source_ids),
            safety_notes=notes,
            model=self._answered_by(answer),
            generated_at=_now(),
        )

    async def report(self, req: ReportRequest) -> ConsolidatedReport:
        """Three sections in parallel. If SOME fail, the report is returned as `partial` and says which and why (a section that
        did not finish is None, never invented). If ALL fail, the first error is raised. Input problems are not partial failures:
        both requests are validated first, so a rejected input is an error and leaves no model call in flight."""
        with self._timed("task_seconds_report"):
            self.resolve_task(Domain.ECOMMERCE, req.ecommerce)
            self.resolve_task(Domain.MEDICAL, req.medical)
            names = ("ecommerce", "medical", "quantum")
            outcomes = await asyncio.gather(
                self.assess(Domain.ECOMMERCE, req.ecommerce),
                self.assess(Domain.MEDICAL, req.medical),
                self.quantum(),
                return_exceptions=True,
            )
            for outcome in outcomes:
                if isinstance(outcome, asyncio.CancelledError):
                    raise outcome  # cancellation is never reported as a partial failure
            failures: list[FailedSection] = []
            first_error: AdvisorError | None = None
            for name, outcome in zip(names, outcomes, strict=True):
                if isinstance(outcome, BaseException):
                    err = outcome if isinstance(outcome, AdvisorError) else AdvisorError()
                    if not isinstance(outcome, AdvisorError):
                        log.error("report section %s failed with an unexpected %s", name, type(outcome).__name__)
                    first_error = first_error or err
                    failures.append(
                        FailedSection(section=name, code=err.code, message=err.user_message, retryable=err.code in _RETRYABLE_CODES)
                    )
            if len(failures) == len(names):
                self._metrics.inc("report_failed_total")
                raise first_error or AdvisorError()
            if failures:
                self._metrics.inc("report_partial_total")
            ecommerce, medical, quantum = (None if isinstance(o, BaseException) else o for o in outcomes)
            generated = _now()
            return ConsolidatedReport(
                status="partial" if failures else "complete",
                ecommerce=ecommerce,
                medical=medical,
                quantum=quantum,
                failed_sections=failures,
                generated_at=generated,
                markdown=build_report(ecommerce, medical, quantum, generated, failures),
            )


def _tier_rank(t: ClinicalTier) -> int:
    return [ClinicalTier.NOT_CLINICAL, ClinicalTier.ADMINISTRATIVE, ClinicalTier.DECISION_SUPPORT, ClinicalTier.AUTONOMOUS_CLINICAL].index(
        t
    )


_BETTER = {
    "classical": "classical AI is the proven, practical choice",
    "neither_proven": "neither approach has shown a quantum advantage; classical AI remains the practical default",
    "quantum": "(not permitted by validation)",
}


def quantum_conclusion(levels: list[QuantumLevelResult]) -> str:
    """Assembled from the three validated analyses; adds only the fixed, source-backed maturity caveat."""
    parts = [f"{lv.level.value.capitalize()} criticality: {_BETTER[lv.analysis.better_today]}." for lv in levels]
    return (
        " ".join(parts) + " Quantum computing is still experimental: it has not been shown to replace LLMs or conventional business"
        " automation, and demonstrated advantages so far are narrow laboratory benchmarks. Treat any future benefit as a"
        " possibility that depends on error-corrected hardware, not as a current capability."
    )
