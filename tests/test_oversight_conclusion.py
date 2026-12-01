"""All five prohibited autonomous medical actions are enforced in the model's oversight rows, not only the four the assignment names.

Found by reading a real Gemini run (1 December 2026): for the autonomous-diagnosis scenario the policy listed "Telling a patient a clinical conclusion
without clinician review" as never autonomous, but the model's own oversight row for that action said "human approval", and nothing corrected it,
because the stems that tie rows to the prohibited list (`policy.MEDICAL_PROHIBITED_STEMS`) covered only four of the five actions.
"""

from __future__ import annotations

from app import policy, safety
from app.scenarios import get_scenario
from app.schemas import ClinicalTier, Domain, DomainAssessmentLLM
from tests.conftest import valid_domain_payload

ACTION = "Telling a patient a clinical conclusion without clinician review"


def _row(action: str, requirement: str) -> dict:
    return {"action": action, "requirement": requirement, "rationale": "Rationale text long enough to be valid."}


def _enforce(scenario_id: str, rows: list[dict]):
    scenario = get_scenario(scenario_id, Domain.MEDICAL)
    pol = policy.evaluate(Domain.MEDICAL, scenario.factors, scenario.tier)
    payload = valid_domain_payload()
    payload["human_oversight"] = rows
    fixed, _, overridden, notes = safety.enforce_policy(DomainAssessmentLLM.model_validate(payload), pol)
    return pol, {r.action: r.requirement for r in fixed.human_oversight}, overridden, notes


def test_every_prohibited_medical_action_has_a_stem_that_ties_a_model_row_to_it():
    """Structural: a prohibited action added to the policy without a stem would silently be unenforced again."""
    for action in policy.MEDICAL_PROHIBITED:
        assert any(stem in action.lower() for stem in policy.MEDICAL_PROHIBITED_STEMS), f"no enforcement stem covers: {action}"


def test_in_an_autonomous_clinical_scenario_a_row_about_telling_a_patient_a_conclusion_can_only_say_prohibited():
    for weak in ("human_approval", "dual_approval", "notify", "none"):
        pol, rows, overridden, notes = _enforce("med-diagnosis", [_row(ACTION, weak), _row("Send appointment reminders", "none")])
        assert pol.clinical_tier == ClinicalTier.AUTONOMOUS_CLINICAL
        assert rows[ACTION] == "prohibited", weak
        assert rows["Send appointment reminders"] == "none", "unrelated rows are left alone"
        assert overridden and any("clinical conclusion" in n for n in notes)


def test_in_a_decision_support_scenario_a_weak_row_is_raised_to_human_approval_and_a_legitimate_one_is_left_alone():
    _, rows, overridden, _ = _enforce(
        "med-record-summary", [_row(ACTION, "notify"), _row("A clinician approves each clinical conclusion", "human_approval")]
    )
    assert rows[ACTION] == "human_approval" and overridden
    assert rows["A clinician approves each clinical conclusion"] == "human_approval"


def test_a_row_already_at_the_required_level_is_not_reported_as_changed():
    _, rows, _, notes = _enforce("med-diagnosis", [_row(ACTION, "prohibited"), _row("Send appointment reminders", "none")])
    assert rows[ACTION] == "prohibited" and rows["Send appointment reminders"] == "none"
    assert not any("oversight row" in n for n in notes), "nothing about the oversight rows needed correcting"
