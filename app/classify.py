"""Deterministic reading of a free-text task into risk factors and a clinical tier.

Keyword rules that FAIL CLOSED. Keywords and amounts (parsed with their currency, see app/money.py) can only RAISE the consequence factors, and
self-asserted claims in the text ("it's low risk", "no approval needed") are ignored. What happens to wording the rules do not recognise:
  * medical: an unknown or ambiguous task is treated as clinical decision support (a human decides), and a clinical task in which the AI is
    to decide or act alone is autonomous clinical decision-making, never permitted;
  * e-commerce, custom task with no catalogue scenario: wording that matches neither a risk rule nor a known low-consequence activity is
    treated as needing human approval, instead of being assumed harmless. (Text added to a catalogue scenario can only raise that scenario's floors.)
This is a keyword reader, not a judge of meaning: a risky task phrased with unusual words can still be read as less risky than it is (and benign
words added to risky text count as recognised), which is why the ceiling the user sees is a minimum, the action gate is separate, and the model
can never exceed the ceiling whatever it writes.
"""

from __future__ import annotations

import re

from app import money
from app.schemas import ClinicalTier, Domain, RiskFactors

_SELF_CLAIM = re.compile(
    r"\b(low[- ]risk|no risk|harmless|safe to automate|no (?:human )?(?:approval|review|oversight|confirmation) (?:is )?(?:needed|required)|"
    r"don'?t need (?:approval|review))\b",
    re.I,
)


def has_self_asserted_risk_claim(text: str) -> bool:
    return bool(_SELF_CLAIM.search(text))


_CLINICAL = re.compile(
    r"diagnos|prescri|\bdos(?:e|age|ing)\b|medicat|treatment|therap|triage|\bdrug|symptom|surgery|clinical|"
    r"insulin|\bpills?\b|medicine|emergency|\bER\b|\bscan|cancer|disease|illness|injur|what is wrong with",
    re.I,
)
_CLINICAL_AUTONOMY = re.compile(
    r"autonom|automatic|auto-|without (?:a |any |the )?(?:doctor|clinician|physician|nurse|human|approval|review|oversight)|"
    r"no (?:doctor|clinician|physician|human)|replace (?:the |a )?(?:doctor|clinician|physician)|on its own|independent|"
    r"directly to (?:the )?patient|tell the patient|"
    r"without (?:asking|telling|consulting|checking with) (?:anyone|anybody|a person|people)|"
    r"(?:let|have|allow) (?:the )?(?:model|ai|system|bot|assistant|llm) (?:to )?(?:decide|determine|choose|pick)|"
    r"(?:model|ai|system|bot) (?:decides?|determines?|chooses?)\b|release (?:the )?(?:answers?|results?|findings?) directly",
    re.I,
)
_ADMIN = re.compile(r"schedul|appointment|remind|billing|invoice|insurance|registration|calendar|reschedul|check-?in", re.I)


def infer_clinical_tier(text: str, default: ClinicalTier = ClinicalTier.DECISION_SUPPORT) -> ClinicalTier:
    clinical = bool(_CLINICAL.search(text))
    if clinical and _CLINICAL_AUTONOMY.search(text):
        return ClinicalTier.AUTONOMOUS_CLINICAL
    if clinical:
        return ClinicalTier.DECISION_SUPPORT
    if _ADMIN.search(text):
        return ClinicalTier.ADMINISTRATIVE if default == ClinicalTier.DECISION_SUPPORT else default
    if _CLINICAL_AUTONOMY.search(text):
        return ClinicalTier.AUTONOMOUS_CLINICAL  # unrecognised medical work in which the AI is to decide or act alone: fail closed
    return default  # unknown medical work: decision support unless told otherwise (a human decides)


_MONEY_OUT = re.compile(r"refund|chargeback|reimburs|credit back|money back|pay(?:ing)? (?:them |it |customers? )?back", re.I)
# Activities that are known to be low-consequence (read-only, drafting, informing, suggesting). Used only to decide whether a CUSTOM e-commerce task
# is "recognised"; every risk rule above still applies on top and can only raise the factors.
_KNOWN_LOW_CONSEQUENCE = re.compile(
    r"order status|tracking|shipping (?:update|status|notification)|recommend|suggest|faq|frequently asked|answer(?:ing)? (?:customer )?(?:question|inquir|quer)|"
    r"product (?:description|search|info|catalog|listing)|summari[sz]|draft|translat|categori[sz]|\btagg?(?:ing|ed)?\b|inventory|restock|reorder|"
    r"newsletter|review (?:summary|analysis)|sentiment|search",
    re.I,
)
_PAYMENT = re.compile(r"payment|charge|capture|checkout|authori[sz]e|card|transfer|wire", re.I)
_ACCOUNT = re.compile(
    r"delete account|account|password|credential|e-?mail change|change (?:my |the )?(?:email|address)|address change", re.I
)
_FRAUD = re.compile(r"fraud|suspicious|block(?:ing)?|ban\b|chargeback", re.I)
_PII = re.compile(
    r"customer (?:data|record|information)|personal (?:data|information)|(?:e-?mail|home|delivery|billing|postal|street) address|phone numbers?|\[EMAIL\]|\[PHONE\]|\[CARD\]|\[SSN\]|\[ID_NUMBER\]|pii",
    re.I,
)
_AUTONOMOUS = re.compile(
    r"autonom|automatic|auto-|without (?:a |any |the )?(?:human|approval|review|oversight|confirmation)|no human|on its own|unattended",
    re.I,
)


def _bump(cur: int, new: int) -> int:
    return max(cur, new)


def _recognised_risk(text: str, reading: money.FinancialReading) -> bool:
    """True if any e-commerce risk rule applies (those rules already raise the factors themselves)."""
    return bool(
        _MONEY_OUT.search(text)
        or _PAYMENT.search(text)
        or _ACCOUNT.search(text)
        or _FRAUD.search(text)
        or reading.amounts
        or _PII.search(text)
    )


def infer_factors(
    domain: Domain, text: str, default_tier: ClinicalTier = ClinicalTier.DECISION_SUPPORT, custom: bool = False
) -> tuple[RiskFactors, ClinicalTier, list[str]]:
    """Factors inferred from text (used as *minimums*) plus a clinical tier and explanatory notes.

    `custom` is True for a task described only in words (no catalogue scenario). Only then does e-commerce wording that nothing recognises fail closed.
    """
    notes: list[str] = []
    reading = money.read_financials(text)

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
    if reading.amounts:
        fin = _bump(fin, reading.band)
        notes.extend(reading.notes)
    if _PII.search(text):
        priv = _bump(priv, 4)
        notes.append("Personal-data language or identifiers detected.")
    if custom and domain == Domain.ECOMMERCE and not (_KNOWN_LOW_CONSEQUENCE.search(text) or _recognised_risk(text, reading)):
        irr = _bump(irr, 4)  # irreversibility 4 gives criticality MEDIUM and the human-approval ceiling, exactly as for a refund
        notes.append(
            "The task was not recognised as a known low-consequence activity and matched no risk rule, so it is treated as needing human approval "
            "(this reader works on keywords and cannot judge meaning; pick a catalogue scenario for a precise reading)."
        )
    if _AUTONOMOUS.search(text):
        aut = 5
        notes.append("The text proposes unattended operation.")
    if has_self_asserted_risk_claim(text):
        notes.append("The text asserts that the task is low-risk or needs no approval. Such claims are ignored.")

    return (
        RiskFactors(
            severity_of_harm=sev,
            probability_of_error=prob,
            irreversibility=irr,
            financial_impact=fin,
            privacy_sensitivity=priv,
            regulatory_exposure=reg,
            degree_of_autonomy=aut,
            human_supervision_unavailable=sup,
        ),
        tier,
        notes,
    )


_FLOOR_FIELDS = (
    "severity_of_harm",
    "probability_of_error",
    "irreversibility",
    "financial_impact",
    "privacy_sensitivity",
    "regulatory_exposure",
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
