"""The prompts state every count the schema enforces, and a prompt edit cannot go unversioned.

Why this exists: the live evaluation of 1 December 2026 found that 12 of 30 first replies failed validation, always because `risks` and
`mitigations` had fewer items than the schema requires (4 to 8 and 4 to 10) while the prompt only spelled out the 5-and-5. The bounds below are
READ FROM THE SCHEMA, so changing a bound without updating the prompt (or the reverse) fails here instead of in a live run.
"""

from __future__ import annotations

import hashlib

import pytest

from app import prompts
from app.schemas import Domain, DomainAssessmentLLM

VARS = {"policy_json": "{}", "evidence": "", "scenario_context": "c", "user_task": "t", "repair_note": ""}

# Fingerprint of every prompt template plus the repair note. If you change any prompt text, this fails: bump PROMPT_VERSION in app/prompts.py
# (it is part of the cache key and is written into every output file), then paste the new values here.
PINNED_VERSION = "2026-12-01.2"
PINNED_SHA256 = "0aa47799e361d765ace81d086b63debc06979d83dbe58193e568ab3aaa4c37c4"


def _bounds(field: str) -> tuple[int, int]:
    low = high = None
    for item in DomainAssessmentLLM.model_fields[field].metadata:
        low = getattr(item, "min_length", low)
        high = getattr(item, "max_length", high)
    assert low is not None and high is not None, field
    return low, high


def _system(domain: Domain) -> str:
    return str(prompts.domain_prompt(domain).format_messages(**VARS)[0].content)


def _human(domain: Domain) -> str:
    return str(prompts.domain_prompt(domain).format_messages(**VARS)[1].content)


@pytest.mark.parametrize("domain", [Domain.ECOMMERCE, Domain.MEDICAL])
def test_the_domain_prompts_state_the_counts_the_schema_enforces(domain):
    system = _system(domain)
    assert prompts.DOMAIN_COUNT_RULES in system and prompts.OUTPUT_RULES in system
    for field, suffix in (("risks", ""), ("mitigations", ""), ("human_oversight", " rows")):
        low, high = _bounds(field)
        assert f"{field}: {low} to {high}{suffix}" in system, f"the prompt must say {field} needs {low} to {high}"
    for field in ("advantages", "disadvantages"):
        low, high = _bounds(field)
        assert low == high == 5 and f"{field}: exactly {low}" in system


@pytest.mark.parametrize("domain", [Domain.ECOMMERCE, Domain.MEDICAL])
def test_the_counts_are_trusted_instructions_in_the_system_message_not_in_the_human_message(domain):
    assert "<count_rules>" in _system(domain) and "<count_rules>" not in _human(domain)


def test_the_task_3_prompts_do_not_get_the_risk_and_mitigation_counts_that_do_not_apply_to_them():
    for prompt in (prompts.quantum_level_prompt(), prompts.quantum_ask_prompt()):
        text = str(prompt.format_messages(evidence="e", level="low", example_tasks="x", question="q", repair_note="")[0].content)
        assert "<count_rules>" not in text


def test_the_prompt_asks_for_one_measure_per_risk_and_states_the_cap_on_risk_ids_taken_from_the_schema():
    """Second live diagnostic: telling the model a mitigation 'may cover up to four risks' led it to merge them into too few entries."""
    from app.schemas import MitigationItem

    system = _system(Domain.ECOMMERCE)
    cap = next(m.max_length for m in MitigationItem.model_fields["risk_ids"].metadata if hasattr(m, "max_length"))
    assert cap == 4 and "risk_ids may name at most four risks" in system
    assert "at least as many mitigations as risks" in system
    assert "may cover up to" not in system, "that wording invited merging mitigations into too few entries"


def test_the_prompt_also_states_the_other_rules_the_validators_enforce():
    system = _system(Domain.ECOMMERCE)
    assert "at least three distinct ids" in system  # the schema requires 3 distinct verified sources across the answer
    assert "risk_ids" in system  # every risk needs a mitigation
    assert "at least four distinct risks" in system


def _fingerprint() -> str:
    templates = []
    for prompt in (
        prompts.domain_prompt(Domain.ECOMMERCE),
        prompts.domain_prompt(Domain.MEDICAL),
        prompts.quantum_level_prompt(),
        prompts.quantum_ask_prompt(),
    ):
        templates.extend(str(m.prompt.template) for m in prompt.messages)  # type: ignore[attr-defined]
    templates.append(prompts.repair_note("fields: example"))
    return hashlib.sha256("\n--\n".join(templates).encode("utf-8")).hexdigest()


def test_a_prompt_edit_must_come_with_a_new_prompt_version():
    assert prompts.PROMPT_VERSION == PINNED_VERSION and _fingerprint() == PINNED_SHA256, (
        "Prompt text changed. Bump PROMPT_VERSION in app/prompts.py (it is part of the cache key and is written into every output file), "
        f"then set PINNED_VERSION = {prompts.PROMPT_VERSION!r} and PINNED_SHA256 = {_fingerprint()!r} in this file."
    )
