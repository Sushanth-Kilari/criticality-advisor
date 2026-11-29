"""Application service: ties the deterministic engine to Gemini.

Flow for a domain assessment:
  resolve (scenario or sanitised text) -> deterministic policy -> Gemini (explains, within the policy)
  -> schema + citation validation (one repair attempt) -> policy enforcement on the output -> result.
The model can never change the policy; it can only explain it and tailor the analysis.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from app import classify, medical_input, policy, prompts, safety
from app.cache import ResultCache
from app.config import Settings
from app.errors import InvalidInputError, OutputValidationError, PatientDataRejectedError
from app.llm import ModelGateway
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
    domain: Domain
    scenario_id: str | None
    title: str
    context: str  # trusted description given to the model
    user_text: str  # sanitised + redacted untrusted text ("" if none)
    factors: RiskFactors
    tier: ClinicalTier
    notes: list[str]


class AdvisorService:
    def __init__(self, gateway: ModelGateway, settings: Settings, cache: ResultCache | None = None) -> None:
        self._gw = gateway
        self._settings = settings
        self._cache = cache or ResultCache(settings.cache_ttl_seconds)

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
            floor, tier, inote = classify.infer_factors(domain, user_text)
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
        rt = self.resolve_task(domain, req)
        return rt, policy.evaluate(domain, rt.factors, rt.tier)

    # ------------------------------------------------------------------ Gemini calls

    async def _structured(self, prompt, variables: dict, schema):
        """Call Gemini; on a validation failure make exactly one repair attempt, then give up."""
        variables = {"repair_note": "", **variables}
        try:
            return await self._gw.ainvoke_structured(prompt, variables, schema)
        except OutputValidationError as first:
            log.warning("model output failed validation; one repair attempt")
            variables["repair_note"] = prompts.repair_note(first.detail or "The answer did not match the required schema.")
            return await self._gw.ainvoke_structured(prompt, variables, schema)

    def _key(self, *parts: object) -> str:
        raw = json.dumps([prompts.PROMPT_VERSION, self._gw.model_name, *parts], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()

    async def assess(self, domain: Domain, req: DomainRequest) -> DomainAssessmentResult:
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
            model=self._gw.model_name,
            generated_at=_now(),
        )

    async def _quantum_level(self, level: str) -> QuantumLevelResult:
        tasks = QUANTUM_LEVEL_TASKS[level]
        variables = {"evidence": prompts.quantum_evidence(), "level": level, "example_tasks": "\n".join(f"- {t}" for t in tasks)}
        analysis = await self._structured(prompts.quantum_level_prompt(), variables, QuantumLevelLLM)
        ids = [i for c in analysis.comparisons for i in c.source_ids]
        return QuantumLevelResult(level=Criticality(level), example_tasks=tasks, analysis=analysis, sources=resolve(ids))

    async def quantum(self) -> QuantumResult:
        async def call() -> list[QuantumLevelResult]:
            return list(await asyncio.gather(*(self._quantum_level(lv) for lv in ("low", "medium", "high"))))

        levels = await self._cache.get_or_compute(self._key("quantum"), call)
        return QuantumResult(levels=levels, conclusion=quantum_conclusion(levels), model=self._gw.model_name, generated_at=_now())

    async def ask_quantum(self, question: str) -> QuantumAnswerResult:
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
            model=self._gw.model_name,
            generated_at=_now(),
        )

    async def report(self, req: ReportRequest) -> ConsolidatedReport:
        # Validate BOTH requests first: a rejected input must not leave another model call already in flight.
        self.resolve_task(Domain.ECOMMERCE, req.ecommerce)
        self.resolve_task(Domain.MEDICAL, req.medical)
        ecommerce, medical, quantum = await asyncio.gather(
            self.assess(Domain.ECOMMERCE, req.ecommerce), self.assess(Domain.MEDICAL, req.medical), self.quantum()
        )
        generated = _now()
        return ConsolidatedReport(
            ecommerce=ecommerce,
            medical=medical,
            quantum=quantum,
            generated_at=generated,
            markdown=build_report(ecommerce, medical, quantum, generated),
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
