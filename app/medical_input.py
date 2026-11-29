"""Detection of patient-identifying or patient-record-style text in the medical module.

The medical module accepts only (a) built-in synthetic scenarios and (b) *generic descriptions of
medical automation tasks*. Text that looks like it contains real patient information is rejected
**before any model call**; nothing from it is sent to Gemini.

Limits, stated plainly: this is pattern matching. It catches obvious identifiers (emails, phone and
ID numbers, MRNs, dates of birth, labelled record fields, titled names, age/sex vignettes, vitals
and lab values, street addresses). It cannot find names written without a title, free-text
descriptions that identify someone indirectly, or any information it has no pattern for. It does
**not** make arbitrary medical text anonymous, and nothing in this application claims that it does.
Redaction in `app/safety.py` stays on as a second, equally imperfect, layer.
"""

from __future__ import annotations

import re

from app.safety import redact_pii

_LABELLED_FIELD = re.compile(
    r"^\s*(?:patient(?:\s+(?:name|id|no\.?|number))?|name|full name|address|dob|date of birth|mrn|uhid|abha|aadhaar|"
    r"nhs number|insurance(?:\s+id)?|policy\s+(?:no\.?|number)|member id|phone|mobile|contact)\s*[:=]",
    re.IGNORECASE | re.MULTILINE,
)
_TITLED_NAME = re.compile(r"\b(?i:mr|mrs|ms|miss|master|smt|shri|sri|dr|prof)\.?\s+[A-Z][a-z]{2,}\b")
_AGE_SEX_VIGNETTE = re.compile(
    r"\b\d{1,3}\s?-?\s?(?:year|yr)s?\s?-?\s?old\b|\b\d{1,3}\s?(?:yo|y/o)\b|"
    r"\b(?:male|female|man|woman|boy|girl)\s*,?\s*(?:aged\s*)?\d{1,3}\s*(?:yrs?|years?)\b",
    re.IGNORECASE,
)
_VITALS_OR_LABS = re.compile(
    r"\b(?:bp|blood pressure|heart rate|pulse|spo2|o2 sat(?:uration)?|temp(?:erature)?|hba1c|glucose|creatinine|"
    r"hemoglobin|haemoglobin|cholesterol|egfr)\b\s*(?:is|was|of)?\s*[:=]?\s*\d|"
    r"\b\d{2,3}\s*/\s*\d{2,3}\s*mm\s?hg\b|\b\d+(?:\.\d+)?\s*(?:mg/dl|mmol/l|bpm|mmhg|g/dl|ng/ml|iu/l)\b",
    re.IGNORECASE,
)
_STREET_ADDRESS = re.compile(
    r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][a-z]+\s+){1,3}(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Nagar|Colony|Marg)\b"
)

_PATTERNS: dict[str, re.Pattern[str]] = {
    "a labelled record field (such as 'Patient:', 'DOB:' or 'MRN:')": _LABELLED_FIELD,
    "a person's name with a title": _TITLED_NAME,
    "an individual's age and sex (case-vignette style)": _AGE_SEX_VIGNETTE,
    "patient-specific vital signs or laboratory values": _VITALS_OR_LABS,
    "a street address": _STREET_ADDRESS,
}

_IDENTIFIER_LABELS = {
    "EMAIL": "an email address",
    "PHONE": "a phone number",
    "CARD": "a payment-card number",
    "SSN": "a national ID number",
    "ID_NUMBER": "a 12-digit ID number",
    "MRN": "a medical record number",
    "DOB": "a date of birth",
}


def find_patient_data(text: str) -> list[str]:
    """Plain-language reasons the text looks patient-identifying (empty list = nothing matched).

    The returned strings describe *categories only*, never the matched text, so they are safe to show.
    """
    reasons: list[str] = []
    _, counts = redact_pii(text)
    reasons.extend(_IDENTIFIER_LABELS.get(label, label) for label in sorted(counts))
    reasons.extend(label for label, pattern in _PATTERNS.items() if pattern.search(text))
    return reasons
