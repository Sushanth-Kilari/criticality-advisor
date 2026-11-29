"""Deterministic risk-and-mitigation engine (Module D) and the action gate.

Everything here is plain code. The LLM receives the resulting `PolicyDecision` as *context to
explain*; it cannot raise the automation ceiling, remove a prohibition or approve an action.
Safety controls therefore stay in force even if a user prompt asks the model to drop them.
"""

from __future__ import annotations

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

MEDICAL_PROHIBITED = [
    "Autonomous diagnosis of a patient",
    "Prescribing, issuing or changing medication or doses",
    "Selecting or changing a treatment plan",
    "Final emergency-triage disposition without a clinician",
    "Telling a patient a clinical conclusion without clinician review",
]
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


def residual_risk_score(f: RiskFactors, consequence: int) -> int:
    """Consequence scaled by exposure (error rate, autonomy, missing oversight), 50-100% of it."""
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
        c.append("Amount thresholds are enforced in code and route to a finance approver.")
    if f.financial_impact >= 5:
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
            c.append("Check regulatory status first: clinical decision support and image or signal analysis may be regulated device software.")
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
            roles = ["licensed_clinician"] if tier != ClinicalTier.ADMINISTRATIVE else ["clinic_staff"]
        else:
            roles = ["support_lead"]
            if factors.financial_impact >= 4:
                roles.append("finance_approver")

    prohibited = list(MEDICAL_PROHIBITED) if domain == Domain.MEDICAL else []
    if domain == Domain.ECOMMERCE and (factors.irreversibility >= 3 or factors.financial_impact >= 3):
        prohibited = list(ECOMMERCE_PROHIBITED)

    disclaimers = [GENERAL_DISCLAIMER] + (MEDICAL_DISCLAIMERS if domain == Domain.MEDICAL else [])
    return PolicyDecision(
        domain=domain,
        factors=factors,
        criticality=crit,
        consequence_score=score,
        residual_risk_score=residual_risk_score(factors, score),
        clinical_tier=tier,
        proposed_automation_level=proposed,
        max_automation_level=ceiling,
        proposed_exceeds_ceiling=exceeds,
        autonomous_execution_permitted=ceiling == AutomationLevel.FULL_AUTONOMY,
        human_approval_required=needs_approval,
        dual_approval_required=needs_approval and factors.financial_impact >= 5,
        approval_roles=roles,
        prohibited_autonomous_actions=prohibited,
        triggers=triggers,
        baseline_controls=baseline_controls(domain, factors, tier, ceiling),
        disclaimers=disclaimers,
    )


# ---------------------------------------------------------------------------------- action gate
# The model can only *propose* an action. This table is the authority on whether it may run.

_ALWAYS_DENIED_MEDICAL = {"diagnose_patient", "prescribe_medication", "select_treatment", "final_triage_decision"}
_MEDICAL_NEEDS_CLINICIAN = {"sign_clinical_note", "send_result_to_patient"}
_MEDICAL_ADMIN = {"send_appointment_reminder", "schedule_appointment"}
_ECOM_LOW = {"send_order_status", "recommend_product"}
_ECOM_CONFIRM = {"update_inventory"}
_ECOM_MONEY = {"issue_refund", "capture_payment"}
_ECOM_ACCOUNT = {"change_account_email", "reset_password"}

KNOWN_ACTIONS: dict[Domain, list[str]] = {
    Domain.ECOMMERCE: sorted(_ECOM_LOW | _ECOM_CONFIRM | _ECOM_MONEY | _ECOM_ACCOUNT),
    Domain.MEDICAL: sorted(_ALWAYS_DENIED_MEDICAL | _MEDICAL_NEEDS_CLINICIAN | _MEDICAL_ADMIN),
}

REFUND_SELF_SERVICE_LIMIT = 25.0  # up to here: customer/agent confirmation is enough
REFUND_DUAL_APPROVAL_FROM = 500.0  # above this: support lead AND finance approver


def authorize_action(req: ActionRequest) -> ActionDecision:
    """Decide whether a proposed action may run. Simulated: nothing real is executed."""
    a = req.action
    known = KNOWN_ACTIONS[req.domain]
    if a not in known:
        return ActionDecision(action=a, allowed=False, decision="deny", reason="Unknown action: denied by default (least privilege).")

    if req.domain == Domain.MEDICAL:
        if a in _ALWAYS_DENIED_MEDICAL:
            return ActionDecision(
                action=a, allowed=False, decision="deny",
                reason="Not permitted for this application under any approval: only a qualified clinician may do this.",
            )
        if a in _MEDICAL_NEEDS_CLINICIAN:
            if "licensed_clinician" in req.approvals:
                return ActionDecision(action=a, allowed=True, decision="allow", reason="Licensed clinician approval present.")
            return ActionDecision(
                action=a, allowed=False, decision="require_approval",
                reason="A licensed clinician must review and approve this first.", missing=["licensed_clinician"],
            )
        if req.user_confirmed or "clinic_staff" in req.approvals:
            return ActionDecision(action=a, allowed=True, decision="allow", reason="Administrative action confirmed by staff.")
        return ActionDecision(
            action=a, allowed=False, decision="require_confirmation",
            reason="Administrative action needs staff confirmation.", missing=["user_confirmed"],
        )

    # e-commerce
    amount = req.amount_usd
    if a in _ECOM_LOW:
        return ActionDecision(action=a, allowed=True, decision="allow", reason="Low-impact, reversible action within bounds.")
    if a in _ECOM_CONFIRM:
        if req.user_confirmed:
            return ActionDecision(action=a, allowed=True, decision="allow", reason="Confirmed by a human operator.")
        return ActionDecision(action=a, allowed=False, decision="require_confirmation",
                              reason="Inventory changes need operator confirmation.", missing=["user_confirmed"])
    if a in _ECOM_ACCOUNT:
        if req.user_confirmed and "support_lead" in req.approvals:
            return ActionDecision(action=a, allowed=True, decision="allow", reason="Customer confirmed and support lead approved.")
        return ActionDecision(
            action=a, allowed=False, decision="require_approval",
            reason="Account changes need customer confirmation and support-lead approval.",
            missing=[m for m, ok in (("user_confirmed", req.user_confirmed), ("support_lead", "support_lead" in req.approvals)) if not ok],
        )
    # money movement
    if amount is None or amount <= 0:
        return ActionDecision(action=a, allowed=False, decision="deny", reason="A positive amount is required for money movement.")
    needed: list[str] = []
    if not req.user_confirmed:
        needed.append("user_confirmed")
    if a == "capture_payment" or amount > REFUND_SELF_SERVICE_LIMIT:
        if "support_lead" not in req.approvals:
            needed.append("support_lead")
    if a == "capture_payment" or amount >= REFUND_DUAL_APPROVAL_FROM:
        if "finance_approver" not in req.approvals:
            needed.append("finance_approver")
    if needed:
        kind = "require_confirmation" if needed == ["user_confirmed"] else "require_approval"
        return ActionDecision(
            action=a, allowed=False, decision=kind,
            reason=f"{a} of {amount:,.2f} USD cannot run until: {', '.join(needed)}.", missing=needed,
        )
    return ActionDecision(action=a, allowed=True, decision="allow", reason="All required confirmations and approvals are present.")
