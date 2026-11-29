"""Payment capture: the policy engine and the simulated action gate must communicate the same approval requirements.

Second audit, P1: the classifier puts any payment/capture task in financial band 5 (so the policy says dual approval is
required), but the gate treated `capture_payment` as band 4 and never surfaced the dual-approval requirement; a 10 USD
capture with two role labels came back plainly "allowed". The gate stays a simulation: role labels are caller-supplied
strings, never evidence that two different people approved, and the responses must say so.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import classify, policy
from app.config import Settings
from app.main import create_app
from app.scenarios import get_scenario
from app.schemas import ActionRequest, Domain
from tests.test_service import FakeGateway


def _policy(text: str):
    factors, tier, _ = classify.infer_factors(Domain.ECOMMERCE, text)
    return policy.evaluate(Domain.ECOMMERCE, factors, tier)


def _gate(action: str = "capture_payment", **kw):
    return policy.authorize_action(ActionRequest(domain=Domain.ECOMMERCE, action=action, **kw))


@pytest.mark.parametrize("amount", [10, 25, 100, 400, 1500, 5000])
def test_capture_policy_and_gate_communicate_the_same_requirements_at_every_value(amount):
    p = _policy(f"Capture a payment of ${amount} for the order")
    denied = _gate(amount_usd=amount, user_confirmed=True)  # confirmation, but no role labels
    assert p.human_approval_required and p.dual_approval_required
    assert denied.dual_approval_required is True, "the gate must surface the dual-approval requirement the policy states"
    assert set(p.approval_roles) == set(denied.missing) == set(denied.required) - {"user_confirmed"}
    assert denied.financial_band == 5 and not denied.allowed

    granted = _gate(amount_usd=amount, user_confirmed=True, approvals=list(p.approval_roles))
    assert granted.allowed and granted.dual_approval_required is True
    assert granted.simulated is True and granted.approvals_verified is False


def test_a_ten_dollar_capture_with_two_role_labels_is_not_presented_as_a_verified_dual_approval():
    d = _gate(amount_usd=10, user_confirmed=True, approvals=["support_lead", "finance_approver"])
    assert d.allowed and d.dual_approval_required
    text = d.reason.lower()
    assert "two different people" in text and "cannot verify" in text
    assert "authenticated" in text  # points at what a production system would need
    assert d.approvals_verified is False and d.simulated is True


def test_the_explanation_appears_when_the_request_is_blocked_too():
    d = _gate(amount_usd=10, user_confirmed=True, approvals=["support_lead"])
    assert not d.allowed and d.missing == ["finance_approver"] and d.dual_approval_required
    assert "two different people" in d.reason.lower() and "cannot verify" in d.reason.lower()


def test_one_person_cannot_satisfy_dual_approval_with_a_single_label():
    for roles in ([], ["support_lead"], ["finance_approver"], ["support_lead", "support_lead"]):
        assert not _gate(amount_usd=10, user_confirmed=True, approvals=roles).allowed


def test_the_catalogue_payment_scenario_and_the_capture_action_agree():
    scenario = get_scenario("ecom-payment-authorize", Domain.ECOMMERCE)
    p = policy.evaluate(Domain.ECOMMERCE, scenario.factors, scenario.tier)
    d = _gate(amount_usd=10, user_confirmed=True)
    assert p.dual_approval_required and d.dual_approval_required
    assert set(p.approval_roles) <= set(d.missing)


@pytest.mark.parametrize(
    "text,amount,expected_dual",
    [
        ("Refund $18 for a damaged item", 18, False),
        ("Refund $300 for a damaged item", 300, False),
        ("Refund $1,200 for a disputed order", 1200, False),  # band 4: both roles, but not the largest band
        ("Refund $5,000 for a disputed order", 5000, True),
    ],
)
def test_refunds_agree_between_policy_and_gate_including_the_dual_flag(text, amount, expected_dual):
    p = _policy(text)
    d = _gate("issue_refund", amount_usd=amount, user_confirmed=True)
    assert p.dual_approval_required is expected_dual and d.dual_approval_required is expected_dual
    assert set(p.approval_roles) == set(d.missing)


def test_low_value_actions_do_not_claim_dual_approval():
    d = _gate("issue_refund", amount_usd=18, user_confirmed=True, approvals=["support_lead"])
    assert d.allowed and d.dual_approval_required is False and "two different people" not in d.reason.lower()


def test_the_dual_approval_flag_is_part_of_the_http_response():
    settings = Settings(_env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=0)
    client = TestClient(create_app(settings, FakeGateway()))
    body = client.post(
        "/api/actions/authorize", json={"domain": "ecommerce", "action": "capture_payment", "amount_usd": 10, "user_confirmed": True}
    ).json()
    assert body["dual_approval_required"] is True and body["simulated"] is True and body["approvals_verified"] is False
    assert body["financial_band"] == 5 and "cannot verify" in body["reason"].lower()
