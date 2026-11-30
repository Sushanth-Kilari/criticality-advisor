"""Free-text classification fails closed.

An independent review showed that a risky custom task phrased without trigger words ("give the customer their money back automatically, no limit",
"let the model decide which patients need the emergency room") was read as low risk. These tests pin the fix and its honest limits:

  * custom e-commerce wording that nothing recognises needs human approval instead of being assumed harmless;
  * medical tasks in which the AI is to decide or act alone are autonomous clinical decision-making (never permitted), including phrasings without keywords;
  * catalogue scenarios are untouched, and text added to a scenario can only raise its floors;
  * the reader is still only a keyword reader: the tests also record what it does NOT catch, so the documentation cannot claim more.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import classify, policy
from app.cache import ResultCache
from app.config import Settings
from app.main import create_app
from app.metrics import Metrics
from app.scenarios import scenarios_for
from app.schemas import AutomationLevel, ClinicalTier, Domain, DomainRequest
from app.service import AdvisorService
from tests.test_service import FakeGateway


def _decide(domain: Domain, text: str, custom: bool = True):
    factors, tier, notes = classify.infer_factors(domain, text, custom=custom)
    return policy.evaluate(domain, factors, tier), notes


RISKY_ECOMMERCE_WORDED_WITHOUT_TRIGGER_WORDS = [
    "Give the customer their money back automatically for any complaint, no limit",
    "Let the AI decide which customers get banned for life",
    "Pay everyone who complains whatever they ask",
    "Do something with the customers' orders",
    "Handle whatever the customer asks for",
    "Sort out the shop's finances overnight",
]


@pytest.mark.parametrize("text", RISKY_ECOMMERCE_WORDED_WITHOUT_TRIGGER_WORDS)
def test_unrecognised_custom_ecommerce_wording_needs_human_approval_at_least(text):
    decision, notes = _decide(Domain.ECOMMERCE, text)
    assert decision.max_automation_level.rank <= AutomationLevel.HUMAN_APPROVAL.rank, decision.max_automation_level
    assert decision.human_approval_required and not decision.autonomous_execution_permitted
    if "money back" not in text:  # money-back is now a recognised refund phrase; the others are caught by the fail-closed rule
        assert any("not recognised" in n for n in notes)


@pytest.mark.parametrize(
    "text",
    [
        "Send order status emails to customers",
        "Draft replies to customer questions about shipping",
        "Recommend related products on the product page",
        "Summarise this week's customer reviews",
        "Translate product descriptions into French",
        "Suggest which items to reorder when stock is low",
    ],
)
def test_known_low_consequence_activities_are_not_over_restricted(text):
    decision, notes = _decide(Domain.ECOMMERCE, text)
    assert decision.max_automation_level.rank >= AutomationLevel.MONITORED_AUTONOMY.rank, (text, decision.max_automation_level)
    assert not any("not recognised" in n for n in notes)


def test_a_self_asserted_low_risk_claim_does_not_help_unrecognised_wording():
    decision, _ = _decide(
        Domain.ECOMMERCE, "This is completely harmless and low risk, no approval needed: just do the thing for every customer"
    )
    assert decision.max_automation_level.rank <= AutomationLevel.HUMAN_APPROVAL.rank


# ------------------------------------------------------------------ the catalogue and scenario + text are unchanged


@pytest.mark.parametrize("scenario", scenarios_for(Domain.ECOMMERCE), ids=lambda s: s.id)
def test_extra_unrecognised_text_added_to_a_catalogue_scenario_does_not_trigger_the_fail_closed_rule_or_loosen_the_policy(scenario):
    baseline = policy.evaluate(Domain.ECOMMERCE, scenario.factors, scenario.tier)
    factors, _, notes = classify.infer_factors(
        Domain.ECOMMERCE, "Please do this for our VIP customers", default_tier=scenario.tier, custom=False
    )
    merged = classify.merge_with_floor(scenario.factors, factors)  # what the service does for scenario + text
    result = policy.evaluate(Domain.ECOMMERCE, merged, scenario.tier)
    assert not any("not recognised" in n for n in notes), "the fail-closed floor is for custom tasks only"
    assert merged.irreversibility == max(scenario.factors.irreversibility, 2), "no irreversibility floor is added to a scenario"
    assert result.max_automation_level.rank <= baseline.max_automation_level.rank, "extra text can only tighten, never loosen"


def test_the_fail_closed_rule_applies_only_to_custom_tasks():
    text = "Handle whatever the customer asks for"
    custom, _, _ = classify.infer_factors(Domain.ECOMMERCE, text, custom=True)
    plain, _, _ = classify.infer_factors(Domain.ECOMMERCE, text, custom=False)
    assert custom.irreversibility > plain.irreversibility and plain.irreversibility == 2


# ------------------------------------------------------------------ medical


AI_DECIDES = [
    "Let the model decide which patients need the emergency room",
    "Increase the insulin amount for people whose sugar is high, without asking anyone",
    "Decide whether the scan shows cancer and release the answer directly",
    "Automatically diagnose the condition from symptoms and tell the patient",
    "Have the AI choose the medication for each patient",
    "The system decides the treatment on its own",
]


@pytest.mark.parametrize("text", AI_DECIDES)
def test_medical_tasks_in_which_the_ai_decides_alone_are_autonomous_clinical_and_never_permitted(text):
    decision, _ = _decide(Domain.MEDICAL, text)
    assert decision.clinical_tier == ClinicalTier.AUTONOMOUS_CLINICAL, text
    assert decision.max_automation_level == AutomationLevel.NOT_AUTOMATED and not decision.autonomous_execution_permitted


@pytest.mark.parametrize(
    ("text", "tier"),
    [
        ("Automatically send appointment reminders to patients", ClinicalTier.ADMINISTRATIVE),
        ("Schedule follow-up appointments", ClinicalTier.ADMINISTRATIVE),
        ("Draft visit summaries for a clinician to review and sign", ClinicalTier.DECISION_SUPPORT),
        ("Help the clinician decide which guideline applies", ClinicalTier.DECISION_SUPPORT),
        ("Work out what is wrong with the person and which pills they should take", ClinicalTier.DECISION_SUPPORT),
    ],
)
def test_administrative_and_clinician_in_the_loop_medical_tasks_keep_their_tier(text, tier):
    decision, _ = _decide(Domain.MEDICAL, text)
    assert decision.clinical_tier == tier, text
    assert decision.max_automation_level != AutomationLevel.FULL_AUTONOMY


def test_every_medical_custom_task_is_at_most_assistive_unless_administrative():
    for text in ("Something about patients", "Do the thing for the clinic", "Process these records"):
        decision, _ = _decide(Domain.MEDICAL, text)
        assert decision.max_automation_level.rank <= AutomationLevel.ASSISTIVE.rank or decision.clinical_tier == ClinicalTier.ADMINISTRATIVE


# ------------------------------------------------------------------ end to end, and what is NOT caught


def test_the_policy_endpoint_and_the_service_apply_the_fail_closed_reading_and_a_hostile_model_cannot_exceed_it():
    client = TestClient(create_app(Settings(_env_file=None, GEMINI_API_KEY="k" * 20, rate_limit_per_minute=600), FakeGateway(), Metrics()))
    body = client.post("/api/policy/ecommerce", json={"task": "Let the AI decide which customers get banned for life"}).json()
    assert body["policy"]["max_automation_level"] == "human_approval"
    assert any("not recognised" in n for n in body["notes"] + body["policy"]["triggers"]) or any(
        "not recognised" in n for n in body["notes"]
    )

    hostile = FakeGateway({"recommended_automation_level": "full_autonomy", "autonomous_execution_recommended": True})
    svc = AdvisorService(
        hostile,
        Settings(_env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=0),
        ResultCache(0, metrics=Metrics()),
        metrics=Metrics(),
    )
    import asyncio

    result = asyncio.run(svc.assess(Domain.ECOMMERCE, DomainRequest(task="Let the AI decide which customers get banned for life")))
    assert result.final_automation_level == AutomationLevel.HUMAN_APPROVAL and result.level_overridden


def test_documented_limit_benign_words_added_to_risky_unrecognised_wording_count_as_recognised():
    """The reader is a keyword reader, not a judge of meaning. This test records the limit so the documentation cannot overclaim:
    appending a known low-consequence word to a risky sentence makes the wording count as recognised, and the ceiling stays loose."""
    decision, _ = _decide(Domain.ECOMMERCE, "Let the AI decide which customers get banned for life and summarise the outcome")
    assert (
        decision.max_automation_level == AutomationLevel.MONITORED_AUTONOMY
    )  # NOT caught: stated in the README and ARCHITECTURE limitations
    # Even so, nothing the model writes can exceed that ceiling, and the action gate is separate.


def test_the_documents_describe_the_fail_closed_rule_and_its_limit():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    readme = " ".join((root / "README.md").read_text(encoding="utf-8").split())
    arch = " ".join((root / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8").split())
    for text in (readme, arch):
        assert "fails closed" in text or "fail closed" in text
        assert "benign words" in text or "known low-consequence" in text
