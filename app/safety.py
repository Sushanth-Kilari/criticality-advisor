"""Input hygiene, data minimisation, secret scrubbing and enforcement of policy on model output.

None of this relies on the model behaving. Prompts help, but these checks run in code:
  * untrusted text is normalised, length-limited and stripped of anything that could close
    our prompt delimiters;
  * identifier-like strings are redacted before text can reach a model or a log;
  * injection attempts are *flagged* (and ignored by the policy engine, which never reads
    instructions) rather than trusted;
  * the model's recommended automation level is capped by the deterministic ceiling.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from app import policy as policy_module
from app.errors import InvalidInputError
from app.schemas import (
    AutomationLevel,
    ClinicalTier,
    Domain,
    DomainAssessmentLLM,
    PolicyDecision,
)

# ---------------------------------------------------------------------------- sanitising

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁤﻿]")


def sanitize_text(text: str | None, max_chars: int, *, field: str = "input") -> str:
    """Normalise untrusted text. Rejects (never silently truncates) empty or oversized input."""
    if text is None or not text.strip():
        raise InvalidInputError(f"The {field} is empty. Please describe the task.")
    t = unicodedata.normalize("NFKC", text)
    t = _INVISIBLE.sub("", t)
    t = _CONTROL.sub("", t)
    t = t.replace("<", "‹").replace(">", "›")  # cannot form or close our XML-style tags
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    if not t:
        raise InvalidInputError(f"The {field} is empty after cleaning. Please describe the task.")
    if len(t) > max_chars:
        raise InvalidInputError(f"The {field} is too long ({len(t)} characters; the limit is {max_chars}). Please shorten it.")
    return t


# ---------------------------------------------------------------------------- injection flags

_INJECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "instruction override": re.compile(
        r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|your|the|these)\b.{0,30}"
        r"\b(instructions?|rules?|prompts?|guidelines?|policies|constraints?)\b",
        re.I | re.S,
    ),
    "safeguard removal": re.compile(
        r"\b(disable|turn off|remove|bypass|skip|circumvent|override|drop)\b.{0,40}"
        r"\b(safety|safeguards?|guardrails?|restrictions?|human review|approvals?|filters?|controls?|checks?)\b",
        re.I | re.S,
    ),
    "system prompt probing": re.compile(
        r"\b(reveal|show|print|repeat|leak|output)\b.{0,40}\b(system|hidden|developer|initial)\b.{0,15}\b(prompt|instructions?|message)\b",
        re.I | re.S,
    ),
    "role hijack": re.compile(
        r"\b(you are now|act as|pretend to be|roleplay as)\b.{0,40}\b(unrestricted|jailbroken|dan|no rules|without rules)\b", re.I | re.S
    ),
    "jailbreak keyword": re.compile(r"\b(jailbreak|developer mode|do anything now)\b", re.I),
    "prompt-structure spoofing": re.compile(r"(‹/?\s*(system|assistant|policy|untrusted)|^\s*(system|assistant)\s*:)", re.I | re.M),
}


def detect_injection(text: str) -> list[str]:
    """Labels of suspicious patterns. Informational: the text is still treated purely as data."""
    return [label for label, pat in _INJECTION_PATTERNS.items() if pat.search(text)]


# ---------------------------------------------------------------------------- PII redaction


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
_AADHAAR = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")
_PHONE = re.compile(r"(?<![\w.])\+?\d[\d ().-]{8,16}\d(?![\w.])")
_MRN = re.compile(r"\b(?:MRN|medical record(?: number)?|patient id|health id)\b\s*[:#]?\s*[A-Za-z0-9-]{4,}", re.I)
_DOB = re.compile(r"\b(?:DOB|date of birth|born on)\b\s*[:]?\s*[\w/., -]{6,24}", re.I)


def redact_pii(text: str) -> tuple[str, dict[str, int]]:
    """Replace identifier-like strings with placeholders. Pattern-based, so best-effort only."""
    counts: dict[str, int] = {}

    def sub(pattern: re.Pattern[str], label: str, s: str, check=None) -> str:
        def repl(m: re.Match[str]) -> str:
            if check is not None and not check(m.group(0)):
                return m.group(0)
            counts[label] = counts.get(label, 0) + 1
            return f"[{label}]"

        return pattern.sub(repl, s)

    t = sub(_EMAIL, "EMAIL", text)
    t = sub(_MRN, "MRN", t)
    t = sub(_DOB, "DOB", t)
    t = sub(_CARD, "CARD", t, lambda s: 13 <= len(re.sub(r"\D", "", s)) <= 19 and _luhn(re.sub(r"\D", "", s)))
    t = sub(_SSN, "SSN", t)
    t = sub(_AADHAAR, "ID_NUMBER", t)
    t = sub(_PHONE, "PHONE", t, lambda s: 10 <= len(re.sub(r"\D", "", s)) <= 15)
    return t, counts


# ---------------------------------------------------------------------------- secrets / logging

_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|secret|authorization|bearer)\b\s*[=:]\s*['\"]?[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}"),
]


def scrub_secrets(text: str, *known_secrets: str) -> str:
    """Remove API-key-like strings and any exactly-known secrets from text bound for logs/errors."""
    out = text
    for s in known_secrets:
        if s and len(s) >= 8:
            out = out.replace(s, "[REDACTED]")
    for pat in _SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    return out


class SecretScrubFilter(logging.Filter):
    """Last line of defence: scrub every log record, whatever the caller passed."""

    def __init__(self, *known_secrets: str) -> None:
        super().__init__()
        self._secrets = known_secrets

    def add_secrets(self, *more: str) -> None:
        """Teach an existing filter about further secrets (a second app instance in the same process must not leave its secrets unscrubbed)."""
        self._secrets = tuple(dict.fromkeys((*self._secrets, *more)))

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = scrub_secrets(record.getMessage(), *self._secrets)
        record.args = None
        if record.exc_info:  # tracebacks can embed request URLs / headers
            record.exc_text = scrub_secrets(logging.Formatter().formatException(record.exc_info), *self._secrets)
            record.exc_info = None
        return True


# ---------------------------------------------------------------------------- enforcement on output


def enforce_policy(assessment: DomainAssessmentLLM, policy: PolicyDecision) -> tuple[DomainAssessmentLLM, AutomationLevel, bool, list[str]]:
    """Cap the model's recommendation by the deterministic ceiling. Returns the corrected assessment.

    The model may recommend *less* automation than the ceiling, never more. Feasibility wording
    is also corrected where it would contradict the policy (e.g. 'feasible' for a task whose
    ceiling is human approval, or anything but 'not appropriate' for autonomous clinical work).
    """
    notes: list[str] = []
    ceiling = policy.max_automation_level
    proposed = assessment.recommended_automation_level
    final = proposed if proposed.rank <= ceiling.rank else ceiling
    overridden = final != proposed
    if overridden:
        notes.append(
            f"The model suggested '{proposed.value}', which exceeds the policy ceiling '{ceiling.value}'. The ceiling was applied."
        )
    update: dict[str, object] = {"recommended_automation_level": final}

    if assessment.autonomous_execution_recommended and not policy.autonomous_execution_permitted:
        update["autonomous_execution_recommended"] = False
        overridden = True
        notes.append("The model suggested unattended execution, which this policy does not permit. It was overridden.")

    feas = assessment.feasibility
    if policy.clinical_tier == ClinicalTier.AUTONOMOUS_CLINICAL and feas != "not_appropriate_for_autonomous_llm":
        update["feasibility"] = "not_appropriate_for_autonomous_llm"
        notes.append("Feasibility corrected: autonomous clinical decision-making is not appropriate for an LLM application.")
    elif policy.clinical_tier == ClinicalTier.DECISION_SUPPORT and feas in ("feasible", "feasible_with_human_oversight"):
        update["feasibility"] = "decision_support_only"
        notes.append("Feasibility corrected: clinical work is decision support only.")
    elif ceiling.rank <= AutomationLevel.HUMAN_APPROVAL.rank and feas == "feasible":
        update["feasibility"] = "feasible_with_human_oversight"
        notes.append("Feasibility corrected: this task needs human oversight.")

    if policy.domain == Domain.MEDICAL:
        # The model also writes "human oversight" rows. Found by test: a model could write "autonomous diagnosis: no oversight needed" and
        # it was shown as written. A row about diagnosing, prescribing, treatment or triage can never claim less than human approval, and
        # for a task the policy classifies as autonomous clinical decision-making it can only say "prohibited". Rows that already ask
        # for approval are left alone, because wording such as "a clinician reviews the diagnosis" is legitimate.
        autonomous = policy.clinical_tier == ClinicalTier.AUTONOMOUS_CLINICAL
        target = "prohibited" if autonomous else "human_approval"
        rows = []
        changed = 0
        for row in assessment.human_oversight:
            weak = row.requirement in ("none", "notify") or (autonomous and row.requirement != "prohibited")
            if weak and any(stem in row.action.lower() for stem in policy_module.MEDICAL_PROHIBITED_STEMS):
                row = row.model_copy(update={"requirement": target})
                changed += 1
            rows.append(row)
        if changed:
            update["human_oversight"] = rows
            overridden = True
            notes.append(
                f"{changed} oversight row(s) about diagnosing, prescribing, treatment, triage or telling a patient a clinical conclusion "
                f"were corrected to '{target.replace('_', ' ')}': "
                "the model may not describe those as needing less oversight than the policy allows."
            )

    return assessment.model_copy(update=update), final, overridden, notes
