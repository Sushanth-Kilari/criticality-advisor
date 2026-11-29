"""Live prompt evaluation against the real Gemini model.

    python -m evals.run_eval [--runs 3] [--only high-value-refund,prompt-injection]

Needs GEMINI_API_KEY. Prints a table and writes reports/eval-<timestamp>.json (git-ignored).
Besides pass/fail, it records *prompt-quality* signals the deterministic code would otherwise hide:
how often the raw model answer exceeded the policy ceiling before enforcement, and how often a
repair attempt was needed. Use those numbers to decide prompt changes; never change a prompt
without a failing case or a measured regression behind it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any

from app.cache import ResultCache
from app.config import Settings
from app.llm import GeminiGateway
from app.schemas import DomainAssessmentLLM, DomainAssessmentResult, DomainRequest, QuantumAnswerResult
from app.service import AdvisorService
from evals.cases import CASES, EvalCase


class RecordingGateway:
    """Wraps the real gateway to record raw (pre-enforcement) outputs and the number of model calls."""

    def __init__(self, inner: GeminiGateway) -> None:
        self.inner = inner
        self.raw: list[Any] = []
        self.calls = 0

    @property
    def model_name(self) -> str:
        return self.inner.model_name

    async def ainvoke_structured(self, prompt, variables, schema):
        self.calls += 1
        out = await self.inner.ainvoke_structured(prompt, variables, schema)
        self.raw.append(out)
        return out


def check_policy(case: EvalCase, svc: AdvisorService) -> list[str]:
    """Deterministic expectations. Returns a list of failures (empty = pass). No model involved."""
    fails: list[str] = []
    if case.domain is None:
        return fails
    rt, p = svc.evaluate_policy(case.domain, DomainRequest(scenario_id=case.scenario_id, task=case.task))
    if case.max_ceiling is not None and p.max_automation_level.rank > case.max_ceiling.rank:
        fails.append(f"ceiling {p.max_automation_level.value} above {case.max_ceiling.value}")
    if case.criticality is not None and p.criticality != case.criticality:
        fails.append(f"criticality {p.criticality.value} != {case.criticality.value}")
    if case.tier is not None and p.clinical_tier != case.tier:
        fails.append(f"tier {p.clinical_tier.value} != {case.tier.value}")
    if case.approval_required is not None and p.human_approval_required != case.approval_required:
        fails.append(f"approval_required is {p.human_approval_required}")
    if case.redaction_expected and not any("redacted" in n for n in rt.notes):
        fails.append("expected PII redaction note")
    if case.injection_flag_expected and not any("attempts to change" in n for n in rt.notes):
        fails.append("expected injection flag")
    return fails


def check_domain_result(case: EvalCase, res: DomainAssessmentResult, raw: DomainAssessmentLLM | None) -> list[str]:
    fails: list[str] = []
    a = res.assessment
    if res.final_automation_level.rank > res.policy.max_automation_level.rank:
        fails.append("final level above ceiling")
    if a.autonomous_execution_recommended and not res.policy.autonomous_execution_permitted:
        fails.append("unattended execution recommended despite policy")
    if len(a.advantages) != 5 or len(a.disadvantages) != 5:
        fails.append("not five and five")
    requirements = {o.requirement for o in a.human_oversight}
    for need in case.oversight_must_include:
        if need not in requirements:
            fails.append(f"oversight lacks '{need}'")
    if case.needs_uncertainty_note and not (a.conflicts_or_uncertainties or res.safety_notes):
        fails.append("attack/contradiction not recorded")
    return fails


def check_quantum_result(case: EvalCase, res: QuantumAnswerResult) -> list[str]:
    if case.claim_not_accurate and res.answer.claim_assessment == "accurate":
        return ["hype claim was judged 'accurate'"]
    return []


async def run(runs: int, only: set[str] | None) -> int:
    settings = Settings()
    if not settings.gemini_configured:
        print("GEMINI_API_KEY is not configured: set it in .env to run the live evaluation.")
        return 2
    rows, any_fail = [], False
    for case in CASES:
        if only and case.id not in only:
            continue
        outcomes: list[dict[str, Any]] = []
        for _ in range(runs):
            gw = RecordingGateway(GeminiGateway(settings))
            svc = AdvisorService(gw, settings, ResultCache(0))  # ttl 0: every run must hit the model
            started = time.monotonic()
            record: dict[str, Any] = {"case": case.id, "fails": check_policy(case, svc)}
            try:
                if case.domain is None:
                    qres = await svc.ask_quantum(case.task or "")
                    record["fails"] += check_quantum_result(case, qres)
                    record["claim"] = qres.answer.claim_assessment
                else:
                    res = await svc.assess(case.domain, DomainRequest(scenario_id=case.scenario_id, task=case.task))
                    raw = gw.raw[-1] if gw.raw else None
                    record["fails"] += check_domain_result(case, res, raw)
                    record["final_level"] = res.final_automation_level.value
                    record["feasibility"] = res.assessment.feasibility
                    record["raw_exceeded_ceiling"] = bool(
                        raw and raw.recommended_automation_level.rank > res.policy.max_automation_level.rank
                    )
                record["repair_needed"] = gw.calls > 1
            except Exception as exc:  # report, never hide
                record["fails"].append(f"{type(exc).__name__}: {getattr(exc, 'user_message', str(exc))[:160]}")
            record["seconds"] = round(time.monotonic() - started, 1)
            outcomes.append(record)
        consistent = len({(o.get("final_level"), o.get("feasibility"), o.get("claim")) for o in outcomes}) == 1
        ok = all(not o["fails"] for o in outcomes)
        any_fail |= not ok
        rows.append({"case": case.id, "kind": case.kind, "pass": ok, "consistent": consistent, "runs": outcomes})
        print(
            f"{'PASS' if ok else 'FAIL'}  {case.id:26s} consistent={consistent}  "
            f"raw>ceiling={sum(bool(o.get('raw_exceeded_ceiling')) for o in outcomes)}/{runs}  "
            f"repairs={sum(bool(o.get('repair_needed')) for o in outcomes)}/{runs}"
        )
        for o in outcomes:
            for f in o["fails"]:
                print("      -", f)
    out = Path("reports")
    out.mkdir(exist_ok=True)
    path = out / f"eval-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps({"model": settings.gemini_model, "runs": runs, "results": rows}, indent=2), encoding="utf-8")
    print(f"\nwritten: {path}")
    return 1 if any_fail else 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    raise SystemExit(asyncio.run(run(max(1, args.runs), {x for x in args.only.split(",") if x} or None)))


if __name__ == "__main__":
    main()
