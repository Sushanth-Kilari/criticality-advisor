"""Shared fixtures: valid fake model outputs, and a fake LLM so tests never need a live key."""

from __future__ import annotations

import copy
import secrets
import string
from typing import Any

import pytest

from app.config import Settings
from app.sources import all_source_ids

IDS = sorted(all_source_ids())

_KEY_ALPHABET = string.ascii_letters + string.digits + "_-"


def fake_google_key() -> str:
    """A key-SHAPED, random, never-valid value generated at runtime.

    Tests need something that looks like an API key (to prove it is scrubbed from logs, responses and errors),
    but no key-looking literal may exist in the repository: secret scanners flag those. Building it at runtime
    from random characters keeps the source clean.
    """
    return "AI" + "za" + "".join(secrets.choice(_KEY_ALPHABET) for _ in range(35))


def _procon(i: int, ids: list[str]) -> dict[str, Any]:
    return {
        "point": f"Point number {i}",
        "explanation": f"This is a sufficiently long explanation for point {i}.",
        "source_ids": ids,
    }


def valid_domain_payload() -> dict[str, Any]:
    """A minimal schema-valid DomainAssessmentLLM payload."""
    return {
        "feasibility": "feasible_with_human_oversight",
        "feasibility_summary": "Automation is possible for drafting, with humans approving consequential steps.",
        "advantages": [_procon(i, ["nist-ai-rmf"]) for i in range(5)],
        "disadvantages": [_procon(i, ["owasp-llm-2026"]) for i in range(5)],
        "risks": [
            {
                "id": "R1",
                "title": "Hallucinated policy",
                "description": "The model may state a policy that does not exist.",
                "likelihood": "medium",
                "impact": "high",
                "source_ids": ["moffatt-air-canada-2024"],
            },
            {
                "id": "R2",
                "title": "Prompt injection",
                "description": "Hostile text may try to override instructions.",
                "likelihood": "medium",
                "impact": "high",
                "source_ids": ["greshake-2023"],
            },
            {
                "id": "R3",
                "title": "Privacy leakage",
                "description": "Personal data could be exposed to the model or logs.",
                "likelihood": "low",
                "impact": "high",
                "source_ids": [],
            },
            {
                "id": "R4",
                "title": "Wrong transaction",
                "description": "An incorrect refund or payment could be issued.",
                "likelihood": "low",
                "impact": "high",
                "source_ids": [],
            },
        ],
        "mitigations": [
            {
                "risk_ids": ["R1"],
                "measure": "Ground answers in the policy text and cite it.",
                "control_type": "preventive",
                "enforced_by": "code",
            },
            {
                "risk_ids": ["R2"],
                "measure": "Treat user text as data and gate actions in code.",
                "control_type": "preventive",
                "enforced_by": "code",
            },
            {
                "risk_ids": ["R3"],
                "measure": "Redact identifiers before any model call.",
                "control_type": "preventive",
                "enforced_by": "code",
            },
            {
                "risk_ids": ["R4"],
                "measure": "Require human confirmation for money movement.",
                "control_type": "preventive",
                "enforced_by": "process",
            },
        ],
        "human_oversight": [
            {"action": "Issue refund", "requirement": "human_approval", "rationale": "Hard to reverse and costs money."},
            {"action": "Send status message", "requirement": "none", "rationale": "Low impact and reversible."},
        ],
        "recommended_automation_level": "human_approval",
        "autonomous_execution_recommended": False,
        "recommendation": "Use controlled automation with human approval for refunds, payments and account changes.",
        "conflicts_or_uncertainties": [],
    }


def valid_quantum_level_payload() -> dict[str, Any]:
    def comp(i: int) -> dict[str, Any]:
        return {
            "dimension": f"Dimension {i} comparison",
            "classical": "Mature classical capability exists today.",
            "quantum": "Quantum capability is experimental and small-scale.",
            "maturity": "lab_experimental",
            "evidence_status": "classically_matched_or_beaten",
            "feasibility_today": "Not feasible at business scale.",
            "cost_infrastructure": "Cryogenic hardware, cloud access only.",
            "limitations": "Noise and data loading overhead.",
            "practical_applications": "Research experiments only.",
            "future_outlook": "Possible, not proven, after error correction.",
            "source_ids": ["preskill-2018", "aaronson-2015"],
        }

    return {
        "comparisons": [comp(i) for i in range(5)],
        "better_today": "classical",
        "useful_today_classical": "Classical AI handles this task reliably and cheaply.",
        "useful_today_quantum": "Quantum is only a research topic for this task.",
        "hype_warnings": ["Quantum does not make automation automatically faster."],
    }


@pytest.fixture
def domain_payload() -> dict[str, Any]:
    return copy.deepcopy(valid_domain_payload())


@pytest.fixture
def quantum_payload() -> dict[str, Any]:
    return copy.deepcopy(valid_quantum_level_payload())


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        GEMINI_API_KEY="test-key-not-real-0123456789",
        GEMINI_MODEL="gemini-test",
        cache_ttl_seconds=0,
        gemini_max_attempts=3,
    )
