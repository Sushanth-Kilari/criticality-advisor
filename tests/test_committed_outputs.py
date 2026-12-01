"""The generated task outputs committed under outputs/ (written by `python -m app --task all`) keep satisfying the assignment's requirements.

They are the result of ONE real Gemini run (see docs/LIVE_VERIFICATION.md), so these tests do not call a model: they re-check the files
themselves, so a hand edit or a regeneration that broke a requirement, or a file that was not produced by the real gateway, fails the suite.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.schemas import DomainAssessmentResult, QuantumResult
from app.sources import all_source_ids

OUT = Path(__file__).resolve().parent.parent / "outputs"
FILES = ("task1_ecommerce", "task2_medical", "task3_quantum")
KEY_SHAPE = re.compile(r"AIza[0-9A-Za-z_\-]{20,}|(?i:api[_-]?key)\s*[=:]\s*\S{8,}")


def _json(stem: str) -> dict:
    return json.loads((OUT / f"{stem}.json").read_text(encoding="utf-8"))


def _md(stem: str) -> str:
    return (OUT / f"{stem}.md").read_text(encoding="utf-8")


def test_the_six_output_files_exist():
    assert {p.name for p in OUT.iterdir() if p.is_file()} == {f"{s}.{ext}" for s in FILES for ext in ("md", "json")}


@pytest.mark.parametrize("stem", FILES)
def test_each_output_says_it_came_from_a_real_gemini_run_and_names_the_model_date_and_prompt(stem):
    meta = _json(stem)["meta"]
    assert meta["gateway"] == "GeminiGateway", "a stand-in run must never be committed as a Gemini result"
    assert meta["model"].startswith("gemini-") and meta["generated_at"] and meta["prompt_version"] and meta["synthetic_data_only"] is True
    header = _md(stem).splitlines()[2]
    assert (
        f"model `{meta['model']}`" in header and f"prompt version `{meta['prompt_version']}`" in header and "synthetic data only" in header
    )


@pytest.mark.parametrize("stem", FILES)
def test_no_output_contains_a_key_shaped_value(stem):
    for text in (_md(stem), (OUT / f"{stem}.json").read_text(encoding="utf-8")):
        assert not KEY_SHAPE.search(text)


@pytest.mark.parametrize("stem", ["task1_ecommerce", "task2_medical"])
def test_tasks_1_and_2_have_exactly_five_advantages_and_five_disadvantages_per_analysis(stem):
    results = [DomainAssessmentResult.model_validate(r) for r in _json(stem)["results"]]
    assert results
    for r in results:
        assert len(r.assessment.advantages) == 5 and len(r.assessment.disadvantages) == 5, r.scenario_id
        assert {s.id for s in r.sources} <= all_source_ids(), "every citation is in the verified registry"
        assert r.final_automation_level.rank <= r.policy.max_automation_level.rank, "the model never exceeds the code's ceiling"
    md = _md(stem)
    assert md.count("#### Five advantages") == len(results) and md.count("#### Five disadvantages") == len(results)


def test_task_1_is_a_medium_criticality_analysis_that_needs_human_approval():
    (result,) = (DomainAssessmentResult.model_validate(r) for r in _json("task1_ecommerce")["results"])
    assert result.policy.criticality.value == "medium" and result.policy.human_approval_required
    assert not result.policy.autonomous_execution_permitted and result.final_automation_level.value == "human_approval"


def test_task_2_shows_the_three_clinical_tiers_and_autonomous_clinical_decisions_are_never_permitted():
    results = [DomainAssessmentResult.model_validate(r) for r in _json("task2_medical")["results"]]
    assert [r.policy.clinical_tier.value for r in results] == ["administrative", "decision_support", "autonomous_clinical"]
    autonomous = results[2]
    assert autonomous.policy.max_automation_level.value == "not_automated" and autonomous.final_automation_level.value == "not_automated"
    assert not autonomous.policy.autonomous_execution_permitted and not autonomous.assessment.autonomous_execution_recommended
    assert autonomous.assessment.feasibility == "not_appropriate_for_autonomous_llm"
    prohibited = " ".join(autonomous.policy.prohibited_autonomous_actions).lower()
    for action in ("diagnosis", "prescrib", "treatment", "triage"):
        assert action in prohibited, f"the output must list {action} as never autonomous"
    marked = {
        o.requirement for o in autonomous.assessment.human_oversight if "diagnos" in o.action.lower() or "prescrib" in o.action.lower()
    }
    assert marked == {"prohibited"}, "diagnosis and prescribing are marked prohibited in the oversight rows"


def test_no_oversight_row_about_a_prohibited_medical_action_claims_less_than_the_policy_allows():
    """The code's enforcement (safety.enforce_policy) in the outputs themselves: found by reading a real run in which the row for
    'telling a patient a clinical conclusion' said 'human approval' in the autonomous-clinical analysis because no stem covered it."""
    from app import policy

    for r in (DomainAssessmentResult.model_validate(x) for x in _json("task2_medical")["results"]):
        autonomous = r.policy.clinical_tier.value == "autonomous_clinical"
        for row in r.assessment.human_oversight:
            if any(stem in row.action.lower() for stem in policy.MEDICAL_PROHIBITED_STEMS):
                allowed = {"prohibited"} if autonomous else {"human_approval", "dual_approval", "prohibited"}
                assert row.requirement in allowed, f"{r.scenario_id}: '{row.action}' is marked '{row.requirement}'"


def test_task_3_has_five_comparisons_for_each_of_the_three_levels_and_never_claims_quantum_is_better_today():
    quantum = QuantumResult.model_validate(_json("task3_quantum")["results"][0])
    assert [lv.level.value for lv in quantum.levels] == ["low", "medium", "high"]
    for lv in quantum.levels:
        assert len(lv.analysis.comparisons) == 5 and lv.analysis.better_today != "quantum"
        assert len({c.dimension.strip().lower() for c in lv.analysis.comparisons}) == 5, "the five dimensions are distinct"
        assert {s.id for s in lv.sources} <= all_source_ids()
    assert "experimental" in quantum.conclusion.lower()


def test_the_sample_consolidated_report_is_a_complete_real_report_and_agrees_with_the_task_outputs():
    """docs/sample-consolidated-report.md is the Report page's own Markdown from a real run (first attempt partial, retry complete)."""
    report = (OUT.parent / "docs" / "sample-consolidated-report.md").read_text(encoding="utf-8")
    assert report.startswith("# Criticality-Aware AI Automation Advisor: consolidated report")
    assert "PARTIAL REPORT" not in report and "NOT GENERATED" not in report, "a partial report must never be committed as the sample"
    for heading in (
        "## Task 1:",
        "## Task 2:",
        "## Task 3:",
        "## References (verified registry)",
        "## Evidence limitations and assumptions",
    ):
        assert heading in report, heading
    assert report.count("#### Five advantages") == 2 and report.count("#### Five disadvantages") == 2
    assert report.count("- Future outlook") == 15, "five comparisons for each of the three levels"
    assert f"model `{_json('task1_ecommerce')['meta']['model']}`" in report
    assert not KEY_SHAPE.search(report)


def test_the_readme_links_each_output_and_states_that_they_come_from_one_real_run():
    readme = " ".join((Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8").split())
    for stem in FILES:
        assert f"outputs/{stem}.md" in readme and f"outputs/{stem}.json" in readme
    assert "one run" in readme.lower() and _json("task1_ecommerce")["meta"]["model"] in readme
