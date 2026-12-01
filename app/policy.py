"""Deterministic risk-and-mitigation engine (Module D) and the action gate.

Everything here is plain code. The LLM receives the resulting `PolicyDecision` as *context to
explain*; it cannot raise the automation ceiling, remove a prohibition or approve an action.
Safety controls therefore stay in force even if a user prompt asks the model to drop them.
"""

from __future__ import annotations

from app import money
from app.schemas import (
    ActionDecision,
    ActionRequest,
    AutomationLevel,
    ClinicalTier,
    Criticality,
    Domain,
    PolicyDecision,
    RiskFactors,
)

# Weights for the *consequence* factors only: what happens if the task goes wrong.
_WEIGHTS = {
    "severity_of_harm": 0.30,
    "irreversibility": 0.20,
    "financial_impact": 0.20,
    "privacy_sensitivity": 0.15,
    "regulatory_exposure": 0.15,
}
LOW_BELOW = 30
HIGH_FROM = 60

# ---------------------------------------------------------------------------------- approval rules
# ONE source of truth for who must approve what. Both `evaluate()` (the policy decision shown to the
# user) and `authorize_action()` (the gate that decides whether a proposed action may run) call
# `approval_roles_for_band`, so they cannot drift apart again.
ROLE_SUPPORT_LEAD = "support_lead"
ROLE_FINANCE = "finance_approver"
ROLE_CLINICIAN = "licensed_clinician"
ROLE_STAFF = "clinic_staff"

DUAL_APPROVAL_BAND = 5  # largest financial band: needs two *different* people (not verifiable in this simulation)


def approval_roles_for_band(band: int) -> tuple[str, ...]:
    """Roles that must approve a money-moving or irreversible e-commerce action in financial band 1-5.

    Every band needs a support lead (money out and account changes are hard to undo); the upper bands
    (above 500 USD or the equivalent) also need a finance approver. A generic "user confirmed" flag is a
    separate requirement and never substitutes for a role.

    The bands mean three different things, and the implementation keeps them apart:
      * bands 1-3: one role approval (support_lead);
      * band 4: two ROLE approvals (support_lead and finance_approver); no distinct-person rule is stated;
      * band 5: the same two roles AND an explicit rule that they must be two different people (`DUAL_APPROVAL_BAND`).
    The required roles are identical at bands 4 and 5; what differs is the stated separation-of-duties rule. In this
    simulation neither rule is verifiable: the roles are caller-supplied labels, never identities.
    """
    return (ROLE_SUPPORT_LEAD,) if band <= 3 else (ROLE_SUPPORT_LEAD, ROLE_FINANCE)


MEDICAL_PROHIBITED = [
    "Autonomous diagnosis of a patient",
    "Prescribing, issuing or changing medication or doses",
    "Selecting or changing a treatment plan",
    "Final emergency-triage disposition without a clinician",
    "Telling a patient a clinical conclusion without clinician review",
]
# Word stems of the prohibited autonomous medical actions above. Used to keep model-written oversight rows consistent with the policy
# (see safety.enforce_policy); this is a consistency check on text the model wrote, not a detector of user input. EVERY action in
# MEDICAL_PROHIBITED needs a stem here (tests/test_oversight_conclusion.py checks it): a real run once showed the fifth action,
# "telling a patient a clinical conclusion", had none, so a row marking it only "human approval" was shown as written.
MEDICAL_PROHIBITED_STEMS = ("diagnos", "prescrib", "medication", "dosage", "treatment", "triage", "clinical conclusion")
ECOMMERCE_PROHIBITED = [
    "Executing a payment, refund or account change without deterministic authorization and human confirmation",
]
MEDICAL_DISCLAIMERS = [
    "Synthetic data only. Never enter real patient information.",
    "Not medical advice and not a substitute for a qualified clinician. In an emergency contact local emergency services.",
]
GENERAL_DISCLAIMER = "Advisory output from an AI model; a human remains accountable for any decision."


def _norm(v: int) -> float:
    return (v - 1) / 4


def consequence_score(f: RiskFactors) -> int:
    return round(100 * sum(w * _norm(getattr(f, name)) for name, w in _WEIGHTS.items()))


def exposure_adjusted_risk_score(f: RiskFactors, consequence: int) -> int:
    """Exposure-adjusted risk indicator (heuristic): the consequence score scaled to 50-100% of itself by exposure.

    Exposure = how likely errors are, how autonomous the proposal is and how little human supervision exists.
    This is NOT a residual risk: no mitigation or control effect is modelled, and it is not a calibrated
    probability or a validated statistical measure. It only helps rank scenarios relative to each other.
    """
    exposure = (_norm(f.probability_of_error) + _norm(f.degree_of_autonomy) + _norm(f.human_supervision_unavailable)) / 3
    return round(consequence * (0.5 + 0.5 * exposure))


def _criticality(f: RiskFactors, score: int, tier: ClinicalTier, triggers: list[str]) -> Criticality:
    level = Criticality.LOW if score < LOW_BELOW else Criticality.MEDIUM if score < HIGH_FROM else Criticality.HIGH
    order = [Criticality.LOW, Criticality.MEDIUM, Criticality.HIGH]

    def floor(target: Criticality, why: str) -> None:
        nonlocal level
        if order.index(target) > order.index(level):
            level = target
            triggers.append(why)

    if f.severity_of_harm == 5 or (f.severity_of_harm >= 4 and f.irreversibility >= 4):
        floor(Criticality.HIGH, "Severe and/or irreversible harm is possible, so criticality is at least HIGH.")
    if tier in (ClinicalTier.DECISION_SUPPORT, ClinicalTier.AUTONOMOUS_CLINICAL):
        floor(Criticality.HIGH, "Clinical decision-making affects patient health, so criticality is HIGH.")
    if f.irreversibility >= 4:
        floor(Criticality.MEDIUM, "Hard-to-undo action: at least MEDIUM.")
    if f.financial_impact >= 3:
        floor(Criticality.MEDIUM, "Meaningful money at stake: at least MEDIUM.")
    if f.privacy_sensitivity >= 4:
        floor(Criticality.MEDIUM, "Sensitive personal data involved: at least MEDIUM.")
    return level


def _ceiling(f: RiskFactors, crit: Criticality, tier: ClinicalTier, triggers: list[str]) -> AutomationLevel:
    if tier == ClinicalTier.AUTONOMOUS_CLINICAL:
        triggers.append("Autonomous clinical decision-making is not permitted: a qualified human must perform it.")
        return AutomationLevel.NOT_AUTOMATED
    if tier == ClinicalTier.DECISION_SUPPORT or crit == Criticality.HIGH:
        triggers.append("High-criticality work is limited to assistive decision support; a human decides and acts.")
        level = AutomationLevel.ASSISTIVE
    elif crit == Criticality.MEDIUM:
        if max(f.irreversibility, f.financial_impact, f.privacy_sensitivity, f.regulatory_exposure, f.severity_of_harm) >= 4:
            triggers.append("Consequential or irreversible steps need a human approval before they run.")
            level = AutomationLevel.HUMAN_APPROVAL
        else:
            triggers.append("Medium criticality allows controlled automation with monitoring and audit.")
            level = AutomationLevel.MONITORED_AUTONOMY
    else:
        bounded = max(f.irreversibility, f.severity_of_harm, f.privacy_sensitivity, f.financial_impact, f.regulatory_exposure) <= 2
        if bounded:
            triggers.append("Bounded, reversible, low-impact work may run autonomously (with logging and a kill switch).")
            level = AutomationLevel.FULL_AUTONOMY
        else:
            triggers.append("Low criticality, but some impact factors exceed 'bounded': keep humans monitoring.")
            level = AutomationLevel.MONITORED_AUTONOMY
    if tier == ClinicalTier.ADMINISTRATIVE and level.rank > AutomationLevel.MONITORED_AUTONOMY.rank:
        level = AutomationLevel.MONITORED_AUTONOMY
    if f.human_supervision_unavailable >= 4 and level.rank > AutomationLevel.ASSISTIVE.rank:
        triggers.append("No qualified human is available to supervise, so the ceiling is lowered to assistive.")
        level = AutomationLevel.ASSISTIVE
    return level


def baseline_controls(domain: Domain, f: RiskFactors, tier: ClinicalTier, ceiling: AutomationLevel) -> list[str]:
    """Deterministic mitigation set derived from the factors (shown next to the LLM's tailored ones)."""
    c = [
        "Treat all user and external text as untrusted data: it is never placed in system instructions.",
        "Validate every model response against the schema and the verified-source list before showing it.",
        "Log metadata only (no free text, no secrets) and keep no personal data longer than needed.",
    ]
    if f.privacy_sensitivity >= 3:
        c.append("Redact identifier-like strings (email, phone, card, ID numbers) before any model call; send only needed fields.")
    if f.irreversibility >= 3 or f.financial_impact >= 3:
        c.append("Action gate: the model may only propose; code checks the action type and amount and requires human confirmation.")
    if f.financial_impact >= 4:
        c.append(
            "Amount thresholds are enforced in code and route to a finance approver (in addition to a support lead: two role approvals, "
            "which are labels, not verified identities)."
        )
    if f.financial_impact >= DUAL_APPROVAL_BAND:
        c.append("Dual approval (two different people) for the largest financial actions.")
    if ceiling.rank <= AutomationLevel.ASSISTIVE.rank:
        c.append("Show the basis for every suggestion so the human can verify it independently (guards against automation bias).")
    if ceiling == AutomationLevel.FULL_AUTONOMY:
        c.append("Rate limits, a kill switch and sampled human audits, because even low-risk automation drifts.")
    if f.human_supervision_unavailable >= 4:
        c.append("Do not deploy until a named human can supervise; narrow the scope instead.")
    if domain == Domain.MEDICAL:
        c.append("Synthetic data only in this application; real patient data needs a compliant (HIPAA/GDPR/DPDP) deployment.")
        c.append("A licensed clinician reviews and signs anything that enters a record or reaches a patient.")
        c.append("Emergencies are routed to emergency services or a clinician, never handled by this application.")
        if tier != ClinicalTier.ADMINISTRATIVE:
            c.append(
                "Check regulatory status first: clinical decision support and image or signal analysis may be regulated device software."
            )
    return c


def evaluate(domain: Domain, factors: RiskFactors, tier: ClinicalTier) -> PolicyDecision:
    """Pure function: same inputs, same decision. No model involved."""
    if domain == Domain.MEDICAL and tier == ClinicalTier.NOT_CLINICAL:
        tier = ClinicalTier.DECISION_SUPPORT  # unknown medical work is treated conservatively
    if domain == Domain.ECOMMERCE:
        tier = ClinicalTier.NOT_CLINICAL

    triggers: list[str] = []
    score = consequence_score(factors)
    crit = _criticality(factors, score, tier, triggers)
    ceiling = _ceiling(factors, crit, tier, triggers)
    proposed = AutomationLevel.from_rank(factors.degree_of_autonomy - 1)
    exceeds = proposed.rank > ceiling.rank
    if exceeds:
        triggers.append(f"Proposed autonomy ({proposed.value}) is above the permitted ceiling ({ceiling.value}).")

    needs_approval = ceiling.rank <= AutomationLevel.HUMAN_APPROVAL.rank
    roles: list[str] = []
    if needs_approval:
        if domain == Domain.MEDICAL:
            roles = [ROLE_CLINICIAN] if tier != ClinicalTier.ADMINISTRATIVE else [ROLE_STAFF]
        else:
            roles = list(approval_roles_for_band(factors.financial_impact))  # same rule the action gate applies

    prohibited = list(MEDICAL_PROHIBITED) if domain == Domain.MEDICAL else []
    if domain == Domain.ECOMMERCE and (factors.irreversibility >= 3 or factors.financial_impact >= 3):
        prohibited = list(ECOMMERCE_PROHIBITED)

    disclaimers = [GENERAL_DISCLAIMER] + (MEDICAL_DISCLAIMERS if domain == Domain.MEDICAL else [])
    return PolicyDecision(
        domain=domain,
        factors=factors,
        criticality=crit,
        consequence_score=score,
        exposure_adjusted_risk_score=exposure_adjusted_risk_score(factors, score),
        clinical_tier=tier,
        proposed_automation_level=proposed,
        max_automation_level=ceiling,
        proposed_exceeds_ceiling=exceeds,
        autonomous_execution_permitted=ceiling == AutomationLevel.FULL_AUTONOMY,
        human_approval_required=needs_approval,
        dual_approval_required=needs_approval and factors.financial_impact >= DUAL_APPROVAL_BAND,
        approval_roles=roles,
        prohibited_autonomous_actions=prohibited,
        triggers=triggers,
        baseline_controls=baseline_controls(domain, factors, tier, ceiling),
        disclaimers=disclaimers,
    )


# ---------------------------------------------------------------------------------- action gate
# The model can only *propose* an action; `authorize_action` decides whether it may run.
#
# SIMULATION ONLY. The gate trusts the `approvals` and `user_confirmed` fields the caller sends and
# executes nothing. It does not verify any identity. A production system would need authenticated
# users, server-side role verification, a tamper-evident approval audit trail, separation of duties
# for dual approval, trusted backend execution and the relevant compliance controls
# (see docs/ARCHITECTURE.md). None of that is faked here.

_ALWAYS_DENIED_MEDICAL = {"diagnose_patient", "prescribe_medication", "select_treatment", "final_triage_decision"}
_MEDICAL_NEEDS_CLINICIAN = {"sign_clinical_note", "send_result_to_patient"}
_MEDICAL_ADMIN = {"send_appointment_reminder", "schedule_appointment"}
_ECOM_LOW = {"send_order_status", "recommend_product"}
_ECOM_CONFIRM = {"update_inventory"}
_ECOM_ACCOUNT = {"change_account_email", "reset_password"}
# Money-moving actions and the lowest financial band they are ever treated as. Capturing a payment is ALWAYS the top band,
# exactly as the classifier treats any payment task (financial_impact 5), so the policy decision (dual approval required)
# and the gate cannot disagree about it, however small the amount.
MONEY_ACTION_MIN_BAND = {"issue_refund": 1, "capture_payment": DUAL_APPROVAL_BAND}

KNOWN_ACTIONS: dict[Domain, list[str]] = {
    Domain.ECOMMERCE: sorted(_ECOM_LOW | _ECOM_CONFIRM | _ECOM_ACCOUNT | set(MONEY_ACTION_MIN_BAND)),
    Domain.MEDICAL: sorted(_ALWAYS_DENIED_MEDICAL | _MEDICAL_NEEDS_CLINICIAN | _MEDICAL_ADMIN),
}

SIMULATION_NOTE = "Simulation: approvals are caller-supplied labels, not verified identities; nothing is executed."
DUAL_APPROVAL_NOTE = (
    "Dual approval is required: two different people must approve. This simulation cannot verify that the role labels "
    "belong to two different people (they are caller-supplied strings, not identities); a production system needs "
    "authenticated approvers and a server-side separation-of-duties check."
)
TWO_ROLE_NOTE = (
    "Two separate role approvals are required (support_lead and finance_approver). These are role labels the caller supplies, "
    "not verified identities, so this simulation cannot tell who holds either role or whether one person claims both. "
    "The explicit rule that the approvers must be two different people applies at the largest financial band (5)."
)


def _decision(action: str, allowed: bool, kind: str, reason: str, **extra) -> ActionDecision:
    return ActionDecision(action=action, allowed=allowed, decision=kind, reason=reason, **extra)


def _require(
    action: str, req: ActionRequest, required: tuple[str, ...], label: str, band: int | None = None, confirmation: bool = True
) -> ActionDecision:
    """Allow only when the human confirmation (if needed) AND every required role are present. Other roles never count."""
    needs_confirm = confirmation and not req.user_confirmed
    missing = (["user_confirmed"] if needs_confirm else []) + [r for r in required if r not in req.approvals]
    ignored = [r for r in req.approvals if r not in required]
    dual = band is not None and band >= DUAL_APPROVAL_BAND
    note = DUAL_APPROVAL_NOTE if dual else TWO_ROLE_NOTE if len(required) >= 2 else ""
    info = {
        "required": (["user_confirmed"] if confirmation else []) + list(required),
        "ignored_approvals": ignored,
        "financial_band": band,
        "dual_approval_required": dual,
    }
    if not missing:
        reason = f"{label}: confirmation and all required approvals are present." + (f" {note}" if note else "")
        return _decision(action, True, "allow", reason, **info)
    kind = "require_confirmation" if missing == ["user_confirmed"] else "require_approval"
    reason = f"{label} cannot run until: {', '.join(missing)}."
    if ignored:
        reason += f" Approval from {', '.join(ignored)} does not apply to this action."
    if note:
        reason += f" {note}"
    return _decision(action, False, kind, reason, missing=missing, **info)


def authorize_action(req: ActionRequest) -> ActionDecision:
    """Decide whether a proposed action may run. Pure function over the request; executes nothing."""
    a = req.action
    if a not in KNOWN_ACTIONS[req.domain]:
        return _decision(a, False, "deny", "Unknown action: denied by default (least privilege).")

    if req.domain == Domain.MEDICAL:
        if a in _ALWAYS_DENIED_MEDICAL:
            return _decision(
                a, False, "deny", "Not permitted for this application under any approval: only a qualified clinician may do this."
            )
        if a in _MEDICAL_NEEDS_CLINICIAN:
            return _require(a, req, (ROLE_CLINICIAN,), a, confirmation=False)
        if req.user_confirmed or ROLE_STAFF in req.approvals:
            return _decision(a, True, "allow", "Administrative action confirmed by staff.")
        return _decision(a, False, "require_confirmation", "Administrative action needs staff confirmation.", missing=["user_confirmed"])

    if a in _ECOM_LOW:
        return _decision(a, True, "allow", "Low-impact, reversible action within bounds.")
    if a in _ECOM_CONFIRM:
        return _require(a, req, (), a)
    if a in _ECOM_ACCOUNT:
        return _require(a, req, approval_roles_for_band(2), a)

    # money movement: the financial band comes from the USD amount (this contract is USD-only)
    amount = req.amount_usd
    if amount is None or amount <= 0:
        return _decision(a, False, "deny", "A positive amount in USD is required for money movement.")
    band = max(money.band(amount, "USD"), MONEY_ACTION_MIN_BAND[a])
    return _require(a, req, approval_roles_for_band(band), f"{a} of {amount:,.2f} USD (financial band {band})", band)
