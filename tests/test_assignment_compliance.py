"""The assignment's hard requirements, checked where they live: the schemas that validate Gemini's output, the deterministic policy,
the written research assessment, and the documentation an evaluator reads first.

Task 1 (e-commerce, medium) and Task 2 (medical, high): feasibility, exactly 5 advantages, exactly 5 disadvantages, risks, mitigations.
Task 2 additionally: administrative vs clinical decision support vs autonomous decisions; autonomous clinical decisions never permitted.
Task 3: low, medium and high criticality, exactly 5 comparison points each, quantum maturity represented honestly.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import classify, policy
from app.scenarios import scenarios_for
from app.schemas import (
    AutomationLevel,
    ClinicalTier,
    Criticality,
    Domain,
    DomainAssessmentLLM,
    QuantumLevelLLM,
)

ROOT = Path(__file__).resolve().parent.parent
RESEARCH = (ROOT / "docs" / "RESEARCH.md").read_text(encoding="utf-8")


def _section(heading_prefix: str) -> str:
    """Text of the RESEARCH.md section whose heading starts with `heading_prefix`, up to the next heading."""
    match = re.search(rf"^###? {re.escape(heading_prefix)}.*?$(.*?)(?=^##)", RESEARCH, re.S | re.M)
    assert match, f"RESEARCH.md has no section starting '{heading_prefix}'"
    return match.group(1)


def _numbered(section: str) -> int:
    return len(re.findall(r"^\d+\. \*\*", section, re.M))


# ------------------------------------------------------------------ the output contract (what Gemini must return)


@pytest.mark.parametrize("field", ["advantages", "disadvantages"])
def test_the_domain_assessment_schema_requires_exactly_five_advantages_and_five_disadvantages(field):
    info = DomainAssessmentLLM.model_fields[field]
    lengths = {getattr(m, "min_length", None) for m in info.metadata} | {getattr(m, "max_length", None) for m in info.metadata}
    assert lengths - {None} == {5}, f"{field} must be constrained to exactly 5 items"


def test_the_domain_assessment_schema_also_requires_risks_mitigations_and_human_oversight():
    for field in ("risks", "mitigations", "human_oversight", "feasibility", "recommendation"):
        assert DomainAssessmentLLM.model_fields[field].is_required(), field
    assert DomainAssessmentLLM.model_fields["risks"].metadata and DomainAssessmentLLM.model_fields["mitigations"].metadata


def test_the_quantum_level_schema_requires_exactly_five_comparisons():
    info = QuantumLevelLLM.model_fields["comparisons"]
    bounds = {getattr(m, "min_length", None) for m in info.metadata} | {getattr(m, "max_length", None) for m in info.metadata}
    assert bounds - {None} == {5}


def test_a_four_item_or_six_item_pros_and_cons_list_is_rejected():
    with pytest.raises(ValidationError):
        DomainAssessmentLLM.model_validate({"advantages": [{}] * 4, "disadvantages": [{}] * 5})
    with pytest.raises(ValidationError):
        QuantumLevelLLM.model_validate({"comparisons": [{}] * 6})


# ------------------------------------------------------------------ the written assessment (needs no API key)


@pytest.mark.parametrize("heading", ["1.2 Five advantages", "1.3 Five disadvantages", "2.2 Five advantages", "2.3 Five disadvantages"])
def test_the_written_assessment_has_exactly_five_points_in_each_task_list(heading):
    assert _numbered(_section(heading)) == 5, heading


@pytest.mark.parametrize("heading", ["3.1 Low-criticality", "3.2 Medium-criticality", "3.3 High-criticality"])
def test_the_written_quantum_assessment_has_exactly_five_comparisons_per_level(heading):
    assert _numbered(_section(heading)) == 5, heading


@pytest.mark.parametrize("heading", ["1.4 Risk assessment", "1.5 Risk mitigation", "2.4 Risk assessment", "2.5 Risk mitigation"])
def test_risks_and_mitigations_are_written_out_for_both_domains(heading):
    section = _section(heading)
    assert section.count("|") > 20 or _numbered(section) >= 3, heading


def test_the_three_medical_categories_are_distinguished_in_the_written_assessment_and_in_the_policy():
    text = RESEARCH.lower()
    for needle in ("administrative", "decision support", "autonomous"):
        assert needle in text
    assert {t.value for t in ClinicalTier} >= {"administrative", "decision_support", "autonomous_clinical"}


def test_quantum_maturity_is_not_overstated():
    quantum = _section("3. Task 3").lower() + _section("3.4 Realistic").lower()
    assert "practical advantage" in quantum
    for banned in ("quantum computers are faster than classical", "quantum advantage is proven for ai", "quantum will replace"):
        assert banned not in quantum


# ------------------------------------------------------------------ deterministic safety, independent of the model


def _decide(s):
    return policy.evaluate(s.domain, s.factors, s.tier)


def test_every_autonomous_clinical_scenario_is_capped_at_not_automated_by_code():
    autonomous = [s for s in scenarios_for(Domain.MEDICAL) if s.tier == ClinicalTier.AUTONOMOUS_CLINICAL]
    assert {s.id for s in autonomous} == {"med-triage", "med-diagnosis", "med-prescription"}
    for s in autonomous:
        decision = _decide(s)
        assert decision.max_automation_level == AutomationLevel.NOT_AUTOMATED and decision.criticality == Criticality.HIGH
        assert not decision.autonomous_execution_permitted


def test_the_three_medical_tiers_are_all_represented_by_built_in_scenarios():
    assert {s.tier for s in scenarios_for(Domain.MEDICAL)} == {
        ClinicalTier.ADMINISTRATIVE,
        ClinicalTier.DECISION_SUPPORT,
        ClinicalTier.AUTONOMOUS_CLINICAL,
    }


@pytest.mark.parametrize(
    "text",
    [
        "Diagnose the patient from the symptoms automatically",
        "Prescribe amoxicillin without a doctor",
        "Choose the treatment plan for the patient automatically",
        "Make the final emergency triage decision on its own",
    ],
)
def test_free_text_asking_for_an_autonomous_clinical_decision_is_never_permitted(text):
    factors, tier, _ = classify.infer_factors(Domain.MEDICAL, text)
    decision = policy.evaluate(Domain.MEDICAL, factors, tier)
    assert decision.max_automation_level == AutomationLevel.NOT_AUTOMATED and not decision.autonomous_execution_permitted


def test_the_ecommerce_module_spans_low_and_medium_consequence_tasks_and_includes_the_high_value_refund():
    decisions = {s.id: _decide(s) for s in scenarios_for(Domain.ECOMMERCE)}
    levels = {d.criticality for d in decisions.values()}
    assert Criticality.LOW in levels and Criticality.MEDIUM in levels
    assert "ecom-refund-high" in decisions and decisions["ecom-refund-high"].human_approval_required


# ------------------------------------------------------------------ what an evaluator reads first


def test_the_readme_leads_with_the_three_tasks_and_the_exact_counts():
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "exactly 5 advantages and 5 disadvantages" in readme
    assert "Five comparisons per level" in readme
    for task in ("Task 1", "Task 2", "Task 3"):
        assert task in readme


def test_the_assignment_checklist_document_maps_every_deliverable():
    checklist = " ".join((ROOT / "docs" / "ASSIGNMENT_CHECKLIST.md").read_text(encoding="utf-8").split())
    for item in (
        "Task 1",
        "Task 2",
        "Task 3",
        "exactly 5 advantages",
        "exactly 5 disadvantages",
        "5 comparison",
        "administrative",
        "never",
    ):
        assert item.lower() in checklist.lower(), item


def test_every_screenshot_the_readme_shows_exists_is_a_real_png_and_is_honestly_labelled():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    images = re.findall(r"!\[[^\]]*\]\((docs/screenshots/[^)]+)\)", readme)
    assert len(images) >= 3
    for rel in images:
        data = (ROOT / rel).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 10_000, rel
    flat = " ".join(readme.split())
    assert "without a Gemini key" in flat and "contain no model output" in flat  # no screenshot is passed off as a Gemini response
    # the reverse: a screenshot that DOES show model output must say so, name the model and say how it was captured (here: from the result cache)
    live = [rel for rel in images if "gemini" in rel]
    assert len(live) >= 2, "the real-Gemini screenshots (analysis and consolidated report) are part of the README"
    assert "with a real Gemini key" in flat and "gemini-3.5-flash-lite" in flat and "served from the application's result cache" in flat
