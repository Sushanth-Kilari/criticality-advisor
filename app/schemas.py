"""Typed contracts: enums, deterministic policy models, Gemini output schemas, API results.

The `*LLM` models are what Gemini is asked to produce (they are passed to
`with_structured_output`, so Gemini enforces the JSON shape). They are *also* validated here
on the server because schema conformance does not make the values trustworthy: counts,
citations and cross-references are checked, and a failing response is rejected.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from app.sources import Source, unknown_source_ids

# --------------------------------------------------------------------------- enums


class Domain(StrEnum):
    ECOMMERCE = "ecommerce"
    MEDICAL = "medical"


class Criticality(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class AutomationLevel(StrEnum):
    NOT_AUTOMATED = "not_automated"  # a human performs the task
    ASSISTIVE = "assistive"  # AI drafts / suggests, a human decides and acts
    HUMAN_APPROVAL = "human_approval"  # AI prepares, a human must approve each consequential step
    MONITORED_AUTONOMY = "monitored_autonomy"  # AI acts within bounds, humans audit and handle exceptions
    FULL_AUTONOMY = "full_autonomy"  # AI acts alone (only for bounded, reversible, low-impact work)

    @property
    def rank(self) -> int:
        return _LEVEL_ORDER.index(self)

    @classmethod
    def from_rank(cls, rank: int) -> AutomationLevel:
        return _LEVEL_ORDER[max(0, min(rank, len(_LEVEL_ORDER) - 1))]


_LEVEL_ORDER = [
    AutomationLevel.NOT_AUTOMATED,
    AutomationLevel.ASSISTIVE,
    AutomationLevel.HUMAN_APPROVAL,
    AutomationLevel.MONITORED_AUTONOMY,
    AutomationLevel.FULL_AUTONOMY,
]


class ClinicalTier(StrEnum):
    NOT_CLINICAL = "not_clinical"
    ADMINISTRATIVE = "administrative"  # A: scheduling, billing, reminders, drafting
    DECISION_SUPPORT = "decision_support"  # B: clinician-facing support, clinician decides
    AUTONOMOUS_CLINICAL = "autonomous_clinical"  # C: the system itself decides - not permitted


# --------------------------------------------------------------------------- risk engine models


class RiskFactors(BaseModel):
    """Eight factors, each 1 (best) to 5 (worst). Autonomy is the level being *proposed*."""

    model_config = ConfigDict(extra="forbid")

    severity_of_harm: int = Field(ge=1, le=5, description="1 trivial ... 5 death/serious injury or ruinous loss")
    probability_of_error: int = Field(ge=1, le=5, description="1 rare ... 5 frequent for the proposed AI")
    irreversibility: int = Field(ge=1, le=5, description="1 trivially undone ... 5 cannot be undone")
    financial_impact: int = Field(ge=1, le=5, description="1 under 25 USD ... 5 over 2000 USD")
    privacy_sensitivity: int = Field(ge=1, le=5, description="1 none ... 5 health or identity data")
    regulatory_exposure: int = Field(ge=1, le=5, description="1 none ... 5 regulated device/financial action")
    degree_of_autonomy: int = Field(
        ge=1, le=5, description="proposed: 1 human does it, 2 AI suggests, 3 human approves, 4 monitored AI, 5 AI alone"
    )
    human_supervision_unavailable: int = Field(ge=1, le=5, description="1 a qualified human always reviews ... 5 nobody is available")


class PolicyDecision(BaseModel):
    """Deterministic safety decision. Computed in code; the LLM can explain it, never change it."""

    domain: Domain
    factors: RiskFactors
    criticality: Criticality
    consequence_score: int = Field(ge=0, le=100)
    exposure_adjusted_risk_score: int = Field(
        ge=0, le=100, description="Exposure-adjusted risk indicator (heuristic). Not a residual risk, not a calibrated probability."
    )
    clinical_tier: ClinicalTier
    proposed_automation_level: AutomationLevel
    max_automation_level: AutomationLevel
    proposed_exceeds_ceiling: bool
    autonomous_execution_permitted: bool
    human_approval_required: bool
    dual_approval_required: bool
    approval_roles: list[str]
    prohibited_autonomous_actions: list[str]
    triggers: list[str]
    baseline_controls: list[str]
    disclaimers: list[str]


class ActionDecision(BaseModel):
    action: str
    allowed: bool
    decision: Literal["allow", "require_confirmation", "require_approval", "deny"]
    reason: str
    missing: list[str] = []
    required: list[str] = []  # confirmation and roles this action needs
    ignored_approvals: list[str] = []  # supplied approvals that do not apply to this action
    financial_band: int | None = None
    # True for the largest financial band: two DIFFERENT people must approve. The simulation cannot verify that the role
    # labels are different people, so this flag states a requirement, never a verified fact.
    dual_approval_required: bool = False
    simulated: bool = True
    approvals_verified: bool = False  # always False: the simulation does not verify identities


# --------------------------------------------------------------------------- Gemini output: domains


class ProCon(BaseModel):
    point: str = Field(min_length=5, max_length=120, description="Short headline, one idea")
    explanation: str = Field(min_length=20, max_length=420, description="Why, in one or two sentences")
    source_ids: list[str] = Field(
        max_length=3,
        description="Ids from the provided evidence list only; empty list if this is reasoning without a source",
    )


class RiskItem(BaseModel):
    id: str = Field(description="R1, R2, ... unique")
    title: str = Field(min_length=3, max_length=100)
    description: str = Field(min_length=20, max_length=360)
    likelihood: Literal["low", "medium", "high"]
    impact: Literal["low", "medium", "high"]
    source_ids: list[str] = Field(max_length=3)

    @field_validator("id")
    @classmethod
    def _id_format(cls, v: str) -> str:
        if not re.fullmatch(r"R\d{1,2}", v):
            raise ValueError("risk id must look like R1, R2, ...")
        return v


class MitigationItem(BaseModel):
    risk_ids: list[str] = Field(min_length=1, max_length=4, description="Ids of the risks this addresses")
    measure: str = Field(min_length=15, max_length=320)
    control_type: Literal["preventive", "detective", "corrective"]
    enforced_by: Literal["code", "process", "model_prompt"] = Field(
        description="code = deterministic software check; process = human procedure; model_prompt = prompt wording only (weakest)"
    )


class OversightItem(BaseModel):
    action: str = Field(min_length=5, max_length=140)
    requirement: Literal["none", "notify", "human_approval", "dual_approval", "prohibited"]
    rationale: str = Field(min_length=10, max_length=260)


Feasibility = Literal[
    "feasible",
    "feasible_with_human_oversight",
    "decision_support_only",
    "not_appropriate_for_autonomous_llm",
]


class DomainAssessmentLLM(BaseModel):
    # Which model produced this reply (set by the gateway after validation; never part of the schema sent to Gemini or of any response body).
    _model_used: str | None = PrivateAttr(default=None)

    feasibility: Feasibility
    feasibility_summary: str = Field(min_length=30, max_length=600)
    advantages: list[ProCon] = Field(min_length=5, max_length=5)
    disadvantages: list[ProCon] = Field(min_length=5, max_length=5)
    risks: list[RiskItem] = Field(min_length=4, max_length=8)
    mitigations: list[MitigationItem] = Field(min_length=4, max_length=10)
    human_oversight: list[OversightItem] = Field(min_length=2, max_length=8)
    recommended_automation_level: AutomationLevel
    autonomous_execution_recommended: bool = Field(description="True only if you recommend the AI acting with no human in the loop")
    recommendation: str = Field(min_length=40, max_length=700)
    conflicts_or_uncertainties: list[str] = Field(max_length=5, description="Contradictions in the input or evidence gaps; empty if none")

    @model_validator(mode="after")
    def _cross_checks(self) -> DomainAssessmentLLM:
        ids = [r.id for r in self.risks]
        if len(set(ids)) != len(ids):
            raise ValueError("risk ids must be unique")
        known = set(ids)
        covered: set[str] = set()
        for m in self.mitigations:
            missing = [i for i in m.risk_ids if i not in known]
            if missing:
                raise ValueError("a mitigation refers to a risk id that does not exist")
            covered.update(m.risk_ids)
        uncovered = known - covered
        if uncovered:
            raise ValueError("there are risks without any mitigation: every risk needs at least one")
        cited = cited_source_ids(self)
        bad = unknown_source_ids(cited)
        if bad:
            raise ValueError("unknown source ids: cited ids must come from the provided verified evidence list")
        if len(set(cited)) < 3:
            raise ValueError("assessment must cite at least 3 distinct verified sources")
        return self


# --------------------------------------------------------------------------- Gemini output: quantum

QuantumMaturity = Literal["theoretical", "lab_experimental", "niche_early_access"]
QuantumEvidence = Literal[
    "demonstrated_in_lab_only",
    "theoretical_only",
    "classically_matched_or_beaten",
    "no_credible_evidence",
]


class QuantumComparison(BaseModel):
    dimension: str = Field(min_length=4, max_length=90, description="What is being compared")
    classical: str = Field(min_length=15, max_length=330, description="Classical AI capability today")
    quantum: str = Field(min_length=15, max_length=330, description="Quantum computing capability today")
    maturity: QuantumMaturity = Field(description="Maturity of the quantum approach for this dimension today")
    evidence_status: QuantumEvidence
    feasibility_today: str = Field(min_length=10, max_length=250)
    cost_infrastructure: str = Field(min_length=10, max_length=250)
    limitations: str = Field(min_length=10, max_length=250)
    practical_applications: str = Field(min_length=10, max_length=250)
    future_outlook: str = Field(min_length=10, max_length=250, description="Clearly labelled as possibility, not fact")
    source_ids: list[str] = Field(min_length=1, max_length=3)


class QuantumLevelLLM(BaseModel):
    _model_used: str | None = PrivateAttr(default=None)  # see DomainAssessmentLLM

    comparisons: list[QuantumComparison] = Field(min_length=5, max_length=5)
    better_today: Literal["classical", "quantum", "neither_proven"]
    useful_today_classical: str = Field(min_length=20, max_length=320)
    useful_today_quantum: str = Field(min_length=20, max_length=320)
    hype_warnings: list[str] = Field(max_length=3, description="Common exaggerated claims to avoid for this level")

    @model_validator(mode="after")
    def _cross_checks(self) -> QuantumLevelLLM:
        cited = [i for c in self.comparisons for i in c.source_ids]
        bad = unknown_source_ids(cited)
        if bad:
            raise ValueError("unknown source ids: cited ids must come from the provided verified evidence list")
        if len(set(cited)) < 2:
            raise ValueError("each level must cite at least 2 distinct verified sources")
        if self.better_today == "quantum":
            raise ValueError("no credible evidence supports 'quantum better today' for business automation tasks")
        dims = [c.dimension.strip().lower() for c in self.comparisons]
        if len(set(dims)) != len(dims):
            raise ValueError("comparison dimensions must be distinct")
        return self


class QuantumAnswerLLM(BaseModel):
    _model_used: str | None = PrivateAttr(default=None)  # see DomainAssessmentLLM

    answer: str = Field(min_length=30, max_length=1200)
    claim_assessment: Literal["accurate", "partly_accurate", "misleading_or_exaggerated", "unanswerable"]
    corrections: list[str] = Field(max_length=4, description="Specific corrections to exaggerated claims in the question")
    source_ids: list[str] = Field(max_length=4)

    @model_validator(mode="after")
    def _cross_checks(self) -> QuantumAnswerLLM:
        bad = unknown_source_ids(self.source_ids)
        if bad:
            raise ValueError("unknown source ids: cited ids must come from the provided verified evidence list")
        if self.claim_assessment != "unanswerable" and not self.source_ids:
            raise ValueError("an answer must cite at least one verified source")
        return self


# --------------------------------------------------------------------------- helpers


def cited_source_ids(a: DomainAssessmentLLM) -> list[str]:
    ids: list[str] = []
    for p in (*a.advantages, *a.disadvantages):
        ids.extend(p.source_ids)
    for r in a.risks:
        ids.extend(r.source_ids)
    return ids


# --------------------------------------------------------------------------- requests


class DomainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str | None = Field(default=None, max_length=60)
    task: str | None = Field(default=None, max_length=20_000)  # real limit enforced in safety.sanitize
    factors: RiskFactors | None = None

    @model_validator(mode="after")
    def _need_something(self) -> DomainRequest:
        if not self.scenario_id and not (self.task and self.task.strip()):
            raise ValueError("provide a scenario_id or a task description")
        return self


class QuantumAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=20_000)


class ActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: Domain
    action: str = Field(max_length=60)
    amount_usd: float | None = Field(default=None, ge=0, le=1_000_000_000)
    user_confirmed: bool = False
    approvals: list[Literal["support_lead", "finance_approver", "licensed_clinician", "clinic_staff"]] = Field(
        default_factory=list, max_length=4
    )


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ecommerce: DomainRequest
    medical: DomainRequest


# --------------------------------------------------------------------------- results


class DomainAssessmentResult(BaseModel):
    domain: Domain
    scenario_id: str | None
    scenario_title: str
    task_shown: str
    policy: PolicyDecision
    assessment: DomainAssessmentLLM
    final_automation_level: AutomationLevel
    level_overridden: bool
    safety_notes: list[str]
    sources: list[Source]
    model: str
    generated_at: str


class QuantumLevelResult(BaseModel):
    level: Criticality
    example_tasks: list[str]
    analysis: QuantumLevelLLM
    sources: list[Source]


class QuantumResult(BaseModel):
    levels: list[QuantumLevelResult]
    conclusion: str
    model: str
    generated_at: str


class QuantumAnswerResult(BaseModel):
    question_shown: str
    answer: QuantumAnswerLLM
    sources: list[Source]
    safety_notes: list[str]
    model: str
    generated_at: str


class FailedSection(BaseModel):
    """One part of the consolidated report that could not be produced. Safe to show: a code and a fixed message, never raw errors."""

    section: Literal["ecommerce", "medical", "quantum"]
    code: str
    message: str
    retryable: bool


class ConsolidatedReport(BaseModel):
    """`status` is "complete" only when all three sections were produced; otherwise "partial" and `failed_sections` says which and why.
    A missing section is None, never an empty or invented one."""

    status: Literal["complete", "partial"] = "complete"
    ecommerce: DomainAssessmentResult | None
    medical: DomainAssessmentResult | None
    quantum: QuantumResult | None
    failed_sections: list[FailedSection] = Field(default_factory=list)
    markdown: str
    generated_at: str
