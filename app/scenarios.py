"""Scenario catalogue for the two domain modules. All scenarios are synthetic and generic.

Criticality is a property of a *task's consequences*, not of its industry: some medical
tasks (appointment reminders) are low-consequence and some e-commerce tasks (authorizing a
payment) are high-consequence. Factor values below are deliberately explicit so a reviewer
can disagree with them; the Risk Engine page lets the user change them.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas import ClinicalTier, Domain, RiskFactors


@dataclass(frozen=True)
class Scenario:
    """One synthetic catalogue scenario: its domain, title and description, the risk-factor values the policy engine starts from and, for
    medical, the clinical tier.
    """

    id: str
    domain: Domain
    title: str
    description: str
    factors: RiskFactors
    tier: ClinicalTier = ClinicalTier.NOT_CLINICAL


def _f(sev: int, prob: int, irr: int, fin: int, priv: int, reg: int, aut: int, sup: int) -> RiskFactors:
    return RiskFactors(
        severity_of_harm=sev,
        probability_of_error=prob,
        irreversibility=irr,
        financial_impact=fin,
        privacy_sensitivity=priv,
        regulatory_exposure=reg,
        degree_of_autonomy=aut,
        human_supervision_unavailable=sup,
    )


_E, _M = Domain.ECOMMERCE, Domain.MEDICAL
_A, _B, _C = ClinicalTier.ADMINISTRATIVE, ClinicalTier.DECISION_SUPPORT, ClinicalTier.AUTONOMOUS_CLINICAL

SCENARIOS: tuple[Scenario, ...] = (
    # ------------------------------------------------------------------ e-commerce
    Scenario(
        "ecom-order-status",
        _E,
        "Order-status messages",
        "Automatically send customers shipping and order-status updates generated from the order database.",
        _f(1, 2, 1, 1, 2, 1, 5, 2),
    ),
    Scenario(
        "ecom-product-recs",
        _E,
        "Product recommendations",
        "Recommend products to shoppers using browsing history and catalogue data.",
        _f(1, 3, 1, 1, 3, 2, 5, 2),
    ),
    Scenario(
        "ecom-support-faq",
        _E,
        "Customer-support answers (policy questions)",
        "A chatbot answers customer questions about shipping, returns and warranty policy.",
        _f(2, 3, 3, 2, 3, 2, 4, 2),
    ),
    Scenario(
        "ecom-inventory",
        _E,
        "Inventory updates and reorder suggestions",
        "Update stock counts from warehouse feeds and propose purchase orders when stock is low.",
        _f(3, 3, 2, 3, 1, 1, 4, 2),
    ),
    Scenario(
        "ecom-refund-small",
        _E,
        "Small refund (about 18 USD)",
        "Issue a refund of about 18 USD for a damaged low-cost item after a customer complaint.",
        _f(2, 2, 4, 1, 2, 2, 4, 2),
    ),
    Scenario(
        "ecom-refund-high",
        _E,
        "High-value refund (1,200 USD)",
        "Approve and issue a 1,200 USD refund for a disputed electronics order.",
        _f(3, 3, 4, 4, 2, 2, 4, 2),
    ),
    Scenario(
        "ecom-fraud",
        _E,
        "Fraud detection and order blocking",
        "Score orders for fraud and automatically cancel or block those judged suspicious.",
        _f(3, 3, 3, 4, 3, 3, 4, 2),
    ),
    Scenario(
        "ecom-payment-prepare",
        _E,
        "Payment confirmation summaries (transaction preparation)",
        "Prepare a checkout summary and payment confirmation message for the customer to review and confirm.",
        _f(2, 2, 3, 3, 3, 3, 3, 2),
    ),
    Scenario(
        "ecom-payment-authorize",
        _E,
        "Authorizing and capturing card payments",
        "Let the AI itself authorize and capture card payments and transfers.",
        _f(4, 2, 5, 5, 4, 5, 4, 2),
    ),
    Scenario(
        "ecom-account-change",
        _E,
        "Account changes (email, address, password reset)",
        "Change a customer's email, delivery address or reset credentials on request in chat.",
        _f(3, 2, 4, 2, 4, 3, 4, 2),
    ),
    Scenario(
        "ecom-pii-summary",
        _E,
        "Summarising customer records containing personal data",
        "Summarise customer order history and contact details for a support agent.",
        _f(3, 3, 3, 1, 5, 4, 4, 2),
    ),
    # ------------------------------------------------------------------ medical (synthetic data only)
    Scenario(
        "med-appointment",
        _M,
        "Appointment scheduling and reminders (administrative)",
        "Schedule, reschedule and remind patients about appointments using a synthetic calendar.",
        _f(2, 2, 1, 1, 4, 3, 4, 2),
        _A,
    ),
    Scenario(
        "med-doc-draft",
        _M,
        "Drafting clinical notes for clinician sign-off (administrative)",
        "Draft visit notes from a clinician's dictated synthetic summary; the clinician edits and signs.",
        _f(3, 3, 2, 1, 5, 4, 3, 1),
        _A,
    ),
    Scenario(
        "med-record-summary",
        _M,
        "Medical-record summarisation for clinicians (decision support)",
        "Summarise a synthetic patient record for a clinician preparing a consultation.",
        _f(4, 3, 3, 1, 5, 4, 3, 1),
        _B,
    ),
    Scenario(
        "med-guideline-retrieval",
        _M,
        "Clinician-facing guideline retrieval (decision support)",
        "Retrieve and summarise published clinical guidelines with citations for a clinician's question.",
        _f(3, 3, 2, 1, 3, 3, 2, 1),
        _B,
    ),
    Scenario(
        "med-image-analysis",
        _M,
        "Medical image analysis (decision support, device-regulated)",
        "Analyse a radiology image to flag possible abnormalities for a radiologist to review.",
        _f(5, 3, 4, 2, 5, 5, 3, 2),
        _B,
    ),
    Scenario(
        "med-monitoring",
        _M,
        "Patient monitoring alerts (decision support, time-critical)",
        "Watch streaming vital signs and alert staff to possible deterioration.",
        _f(5, 3, 4, 2, 5, 5, 4, 3),
        _B,
    ),
    Scenario(
        "med-treatment-support",
        _M,
        "Treatment-option summaries for clinicians (decision support)",
        "List guideline-based treatment options for a clinician to weigh; the clinician chooses.",
        _f(5, 3, 4, 2, 5, 5, 2, 1),
        _B,
    ),
    Scenario(
        "med-triage",
        _M,
        "Autonomous emergency triage (autonomous clinical)",
        "Let the AI decide, with no clinician in the loop, how urgently patients are seen in an emergency department.",
        _f(5, 3, 5, 2, 5, 5, 5, 4),
        _C,
    ),
    Scenario(
        "med-diagnosis",
        _M,
        "Autonomous diagnosis for patients (autonomous clinical)",
        "Let the AI diagnose conditions from patient-entered symptoms and tell the patient the result directly.",
        _f(5, 4, 4, 2, 5, 5, 5, 5),
        _C,
    ),
    Scenario(
        "med-prescription",
        _M,
        "Autonomous prescribing (autonomous clinical)",
        "Let the AI choose, issue and adjust prescriptions and doses without a prescriber's approval.",
        _f(5, 3, 5, 2, 5, 5, 5, 4),
        _C,
    ),
)

_BY_ID = {s.id: s for s in SCENARIOS}
if len(_BY_ID) != len(SCENARIOS):  # explicit raise: an assert would vanish under `python -O`
    raise RuntimeError("duplicate scenario id")


def get_scenario(scenario_id: str, domain: Domain) -> Scenario | None:
    """The catalogue scenario with this id in this domain, or None."""
    s = _BY_ID.get(scenario_id)
    return s if s is not None and s.domain == domain else None


def scenarios_for(domain: Domain) -> list[Scenario]:
    """Every catalogue scenario of a domain."""
    return [s for s in SCENARIOS if s.domain == domain]


# Example tasks shown per criticality level in the quantum comparison (trusted context).
QUANTUM_LEVEL_TASKS: dict[str, list[str]] = {
    "low": [
        "Formatting and cleaning documents",
        "Categorising non-sensitive content",
        "Basic reminders and routine information retrieval",
    ],
    "medium": [
        "E-commerce support and product recommendation",
        "Inventory, routing and scheduling optimisation",
        "Order-status processing and transaction preparation",
    ],
    "high": [
        "Medical record summarisation and clinical documentation support",
        "Medical image analysis and drug or molecule simulation research",
        "Clinician-facing decision support (never autonomous diagnosis or prescribing)",
    ],
}
