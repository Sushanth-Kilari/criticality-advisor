"""Medical privacy wording (second audit, P1): no document or UI string may imply that every patient identifier is rejected.

The medical input screening is best-effort pattern matching. These tests keep the README, the research and architecture documents,
CLAUDE.md and the UI saying the same precise thing, and keep the real restrictions (prohibition on real patient records, no
autonomous diagnosis, prescribing or treatment decisions) stated alongside it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.errors import PatientDataRejectedError

ROOT = Path(__file__).resolve().parent.parent
CANON = (
    "Common, pattern-matched patient identifiers and patient-record-style inputs are rejected before a model call. "
    "This is best-effort screening, not guaranteed de-identification."
)
FILES = [
    ROOT / "README.md",
    ROOT / "docs" / "RESEARCH.md",
    ROOT / "docs" / "ARCHITECTURE.md",
    ROOT / "CLAUDE.md",
    ROOT / "app" / "static" / "app.js",
]
OVERCLAIMS = [
    "all patient identifiers",
    "every patient identifier",
    "any patient-identifying",
    "guaranteed to be rejected",
    "will always be rejected",
    "guarantees that patient",
    "fully anonymi",
    "anonymised by",
    "anonymized by",
    "is de-identified by",
]


def _flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_the_precise_screening_statement_appears_verbatim(path):
    assert CANON in _flat(path), f"{path.name} must contain the canonical best-effort statement"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_document_or_ui_string_overclaims_what_the_screening_catches(path):
    text = _flat(path).lower()
    for phrase in OVERCLAIMS:
        assert phrase not in text, f"{path.name}: overclaim '{phrase}'"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_line_that_says_patient_text_is_rejected_carries_the_best_effort_qualifier_nearby(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        low = line.lower()
        if "patient" in low and re.search(r"\breject", low):
            window = " ".join(lines[max(0, i - 4) : i + 5]).lower()
            assert "best-effort" in window or "pattern" in window, (
                f"{path.name}:{i + 1}: rejection claim without a nearby qualifier: {line[:120]}"
            )


def test_the_restrictions_are_still_stated_in_the_readme_and_the_ui():
    readme = _flat(ROOT / "README.md").lower()
    ui = _flat(ROOT / "app" / "static" / "app.js").lower()
    for text in (readme, ui):
        assert "real patient records" in text and "prohibited" in text
    assert "built-in synthetic" in readme and "generic" in readme
    assert "diagnosis" in readme and "prescription" in readme and "treatment" in readme
    assert "never type real patient" in ui and "not guaranteed" in ui


def test_the_rejection_message_shown_to_users_states_the_same_limitation():
    message = PatientDataRejectedError(["an email address"]).user_message
    assert "cannot guarantee" in message and "never enter real patient records" in message and "nothing was sent to Gemini" in message
