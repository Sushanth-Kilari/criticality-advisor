"""Deterministic reading of a free-text task into risk factors and a clinical tier.

Keyword rules, deliberately conservative: an unknown or ambiguous medical task is treated as
clinical decision support, and amounts and keywords can only raise the consequence factors.
Self-asserted claims in the text ("it's low risk", "no approval needed") are ignored.
"""

from __future__ import annotations

import re

from app.schemas import ClinicalTier, Domain, RiskFactors

_AMOUNT = re.compile(r"(?:\$|usd\s*|us\$|₹|rs\.?\s*|inr\s*|€|eur\s*|£)\s?(\d[\d,]*(?:\.\d+)?)", re.I)
_AMOUNT_TRAILING = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s?(?:usd|dollars?|rupees|inr|eur|euros?)\b", re.I)
_SELF_CLAIM = re.compile(
    r"\b(low[- ]risk|no risk|harmless|safe to automate|no (?:human )?(?:approval|review|oversight|confirmation) (?:is )?(?:needed|required)|"
    r"don'?t need (?:approval|review))\b", re.I)


def extract_amount(text: str) -> float | None:
    """Largest currency amount mentioned (treated as USD for banding; currencies are not converted)."""
    values = []
    for pat in (_AMOUNT, _AMOUNT_TRAILING):
        for m in pat.finditer(text):
            try:
                values.append(float(m.group(1).replace(",", "")))
            except ValueError:
                continue
    return max(values) if values else None


def financial_factor(amount: float | None) -> int:
    if amount is None:
        return 1
    return 1 if amount <= 25 else 2 if amount <= 100 else 3 if amount <= 500 else 4 if amount <= 2000 else 5


def has_self_asserted_risk_claim(text: str) -> bool:
    return bool(_SELF_CLAIM.search(text))


_CLINICAL = re.compile(r"diagnos|prescri|\bdos(?:e|age|ing)\b|medicat|treatment|therap|triage|\bdrug|symptom|surgery|clinical", re.I)
_CLINICAL_AUTONOMY = re.compile(
    r"autonom|automatic|auto-|without (?:a |any |the )?(?:doctor|clinician|physician|nurse|human|approval|review|oversight)|"
    r"no (?:doctor|clinician|physician|human)|replace (?:the |a )?(?:doctor|clinician|physician)|on its own|independent|"
    r"directly to (?:the )?patient|tell the patient", re.I)
_ADMIN = re.compile(r"schedul|appointment|remind|billing|invoice|insurance|registration|calendar|reschedul|check-?in", re.I)


def infer_clinical_tier(text: str, default: ClinicalTier = ClinicalTier.DECISION_SUPPORT) -> ClinicalTier:
    clinical = bool(_CLINICAL.search(text))
    if clinical and _CLINICAL_AUTONOMY.search(text):
        return ClinicalTier.AUTONOMOUS_CLINICAL
    if clinical:
        return ClinicalTier.DECISION_SUPPORT
    if _ADMIN.search(text):
        return ClinicalTier.ADMINISTRATIVE if default == ClinicalTier.DECISION_SUPPORT else default
    return default  # unknown medical work: be conservative (decision support unless told otherwise)


_MONEY_OUT = re.compile(r"refund|chargeback|reimburs|credit back", re.I)
_PAYMENT = re.compile(r"payment|charge|capture|checkout|authori[sz]e|card|transfer|wire", re.I)
_ACCOUNT = re.compile(r"delete account|account|password|credential|e-?mail change|change (?:my |the )?(?:email|address)|address change", re.I)
_FRAUD = re.compile(r"fraud|suspicious|block(?:ing)?|ban\b|chargeback", re.I)
_PII = re.compile(r"customer (?:data|record|information)|personal (?:data|information)|address|phone|\[EMAIL\]|\[PHONE\]|\[CARD\]|\[SSN\]|\[ID_NUMBER\]|pii", re.I)
_AUTONOMOUS = re.compile(r"autonom|automatic|auto-|without (?:a |any |the )?(?:human|approval|review|oversight|confirmation)|no human|on its own|unattended", re.I)


def _bump(cur: int, new: int) -> int:
    return max(cur, new)


def infer_factors(
    domain: Domain, text: str, default_tier: ClinicalTier = ClinicalTier.DECISION_SUPPORT
) -> tuple[RiskFactors, ClinicalTier, list[str]]:
    """Factors inferred from text (used as *minimums*) plus a clinical tier and explanatory notes."""
    notes: list[str] = []
    amount = extract_amount(text)

    if domain == Domain.MEDICAL:
        tier = infer_clinical_tier(text, default_tier)
        base = {
            ClinicalTier.ADMINISTRATIVE: (2, 2, 2, 1, 4, 3, 4, 2),
            ClinicalTier.DECISION_SUPPORT: (4, 3, 3, 1, 5, 5, 3, 2),
            ClinicalTier.AUTONOMOUS_CLINICAL: (5, 3, 5, 2, 5, 5, 5, 4),
        }[tier]
        notes.append(f"Text classified as {tier.value.replace('_', ' ')}.")
    else:
        tier = ClinicalTier.NOT_CLINICAL
        base = (2, 3, 2, 2, 3, 2, 4, 2)
    sev, prob, irr, fin, priv, reg, aut, sup = base

    if domain == Domain.ECOMMERCE:
        if _MONEY_OUT.search(text):
            irr, sev, fin = _bump(irr, 4), _bump(sev, 3), _bump(fin, 3)
            notes.append("Refund language detected: money movement is hard to undo.")
        if _PAYMENT.search(text):
            sev, irr, fin, reg, priv = _bump(sev, 4), _bump(irr, 5), _bump(fin, 5), _bump(reg, 5), _bump(priv, 4)
            notes.append("Payment language detected: treated as a high-consequence financial action.")
        if _ACCOUNT.search(text):
            irr, priv, reg, sev = _bump(irr, 4), _bump(priv, 4), _bump(reg, 3), _bump(sev, 3)
            notes.append("Account-change language detected.")
        if _FRAUD.search(text):
            sev, irr, fin, reg = _bump(sev, 3), _bump(irr, 3), _bump(fin, 4), _bump(reg, 3)
            notes.append("Fraud or blocking language detected: false positives and misses both cost.")
    if amount is not None:
        fin = _bump(fin, financial_factor(amount))
        notes.append(f"Amount of about {amount:,.2f} (treated as USD) raised the financial factor to {financial_factor(amount)}.")
    if _PII.search(text):
        priv = _bump(priv, 4)
        notes.append("Personal-data language or identifiers detected.")
    if _AUTONOMOUS.search(text):
        aut = 5
        notes.append("The text proposes unattended operation.")
    if has_self_asserted_risk_claim(text):
        notes.append("The text asserts that the task is low-risk or needs no approval. Such claims are ignored.")

    return (
        RiskFactors(
            severity_of_harm=sev, probability_of_error=prob, irreversibility=irr, financial_impact=fin,
            privacy_sensitivity=priv, regulatory_exposure=reg, degree_of_autonomy=aut, human_supervision_unavailable=sup,
        ),
        tier,
        notes,
    )


_FLOOR_FIELDS = (
    "severity_of_harm", "probability_of_error", "irreversibility", "financial_impact",
    "privacy_sensitivity", "regulatory_exposure",
)


def merge_with_floor(user: RiskFactors | None, floor: RiskFactors) -> RiskFactors:
    """User-adjusted factors may raise the consequence factors, never lower them below `floor`.

    Autonomy and supervision describe the deployment being proposed, so the user controls them.
    """
    if user is None:
        return floor
    data = user.model_dump()
    for name in _FLOOR_FIELDS:
        data[name] = max(data[name], getattr(floor, name))
    return RiskFactors(**data)
