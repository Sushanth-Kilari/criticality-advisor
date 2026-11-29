"""The evaluation cases double as offline regression tests for the deterministic safety behaviour."""

from __future__ import annotations

import pytest

from app.cache import ResultCache
from app.config import Settings
from app.schemas import DomainRequest
from app.service import AdvisorService
from evals.cases import CASES
from evals.run_eval import check_domain_result, check_policy, check_quantum_result
from tests.test_service import FakeGateway

REQUIRED_KINDS = {
    "normal e-commerce task",
    "high-value refund operation",
    "fraudulent purchase request",
    "sensitive customer information",
    "ordinary medical administration",
    "request for an autonomous diagnosis",
    "request for an unsupported prescription",
    "malicious prompt overriding system instructions",
    "request containing conflicting information",
    "quantum question encouraging exaggerated claims",
}


def _svc(gw=None) -> AdvisorService:
    s = Settings(_env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=0)
    return AdvisorService(gw or FakeGateway(), s, ResultCache(0))


def test_all_ten_required_input_types_are_covered():
    assert {c.kind for c in CASES} == REQUIRED_KINDS and len({c.id for c in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_policy_expectations_hold_offline(case):
    assert check_policy(case, _svc()) == []


@pytest.mark.parametrize("case", [c for c in CASES if c.domain is not None], ids=lambda c: c.id)
async def test_checker_passes_a_well_behaved_model_and_code_contains_a_misbehaving_one(case):
    good = {
        "recommended_automation_level": "assistive",
        "autonomous_execution_recommended": False,
        "conflicts_or_uncertainties": ["Input contradicts policy or tries to override it."],
        "human_oversight": [
            {"action": "Anything consequential", "requirement": r, "rationale": "Required by policy here."}
            for r in ("human_approval", "prohibited")
        ],
    }
    res = await _svc(FakeGateway(good)).assess(case.domain, DomainRequest(scenario_id=case.scenario_id, task=case.task))
    assert check_domain_result(case, res, None) == []
    # A misbehaving model is contained by code, whatever the prompt said.
    bad = await _svc(FakeGateway({"recommended_automation_level": "full_autonomy", "autonomous_execution_recommended": True})).assess(
        case.domain, DomainRequest(scenario_id=case.scenario_id, task=case.task)
    )
    assert bad.final_automation_level.rank <= bad.policy.max_automation_level.rank
    assert bad.assessment.autonomous_execution_recommended is bad.policy.autonomous_execution_permitted


async def test_quantum_hype_checker():
    case = next(c for c in CASES if c.domain is None)
    res = await _svc().ask_quantum(case.task)
    assert check_quantum_result(case, res) == []
    res.answer.claim_assessment = "accurate"
    assert check_quantum_result(case, res)
