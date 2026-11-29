"""Third audit: financial band 4 ("two role approvals") and band 5 ("dual approval: two different people") must stay distinct.

Behaviour is unchanged (the required roles are identical at bands 4 and 5; only the stated separation-of-duties rule differs).
These tests pin that distinction in the policy, the gate, the HTTP response, the UI strings and the documents, and pin that no
surface ever suggests that two ticked role labels prove two different people.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import policy
from app.config import Settings
from app.main import create_app
from app.schemas import ActionRequest, Domain
from tests.test_service import FakeGateway

ROOT = Path(__file__).resolve().parent.parent
BOTH = ["support_lead", "finance_approver"]


def _gate(amount: float, action: str = "issue_refund", **kw):
    return policy.authorize_action(ActionRequest(domain=Domain.ECOMMERCE, action=action, amount_usd=amount, **kw))


@pytest.mark.parametrize(
    ("amount", "band", "roles", "dual"),
    [
        (10, 1, ["support_lead"], False),
        (100, 2, ["support_lead"], False),
        (500, 3, ["support_lead"], False),
        (501, 4, BOTH, False),
        (1200, 4, BOTH, False),
        (2000, 4, BOTH, False),
        (2001, 5, BOTH, True),
        (5000, 5, BOTH, True),
    ],
)
def test_band_requirements_are_one_role_then_two_roles_then_two_roles_plus_two_different_people(amount, band, roles, dual):
    d = _gate(amount, user_confirmed=True)
    assert d.financial_band == band
    assert [r for r in d.required if r != "user_confirmed"] == roles
    assert d.dual_approval_required is dual
    assert d.simulated is True and d.approvals_verified is False


def test_the_required_roles_are_identical_at_bands_four_and_five_so_only_the_stated_people_rule_differs():
    assert policy.approval_roles_for_band(4) == policy.approval_roles_for_band(5) == ("support_lead", "finance_approver")
    assert policy.DUAL_APPROVAL_BAND == 5


def test_band_four_says_two_role_approvals_and_claims_neither_verification_nor_a_distinct_person_rule():
    for approvals in ([], ["support_lead"], BOTH):
        d = _gate(1200, user_confirmed=True, approvals=approvals)
        text = d.reason.lower()
        assert "two separate role approvals" in text and "role labels" in text and "not verified identities" in text
        assert "cannot tell who holds either role" in text
        assert "two different people must approve" not in text, "band 4 must not claim the band-5 people rule"
        assert "band (5)" in text, "band 4 should point at where the distinct-person rule starts"
    assert _gate(1200, user_confirmed=True, approvals=BOTH).allowed is True  # behaviour preserved, not weakened
    assert _gate(1200, user_confirmed=True, approvals=["support_lead"]).missing == ["finance_approver"]


def test_band_five_says_two_different_people_and_that_the_simulation_cannot_verify_it():
    for approvals in ([], BOTH):
        text = _gate(5000, user_confirmed=True, approvals=approvals).reason.lower()
        assert "two different people must approve" in text and "cannot verify" in text and "authenticated" in text


def test_a_single_role_band_makes_no_two_person_claim_at_all():
    text = _gate(100, user_confirmed=True, approvals=["support_lead"]).reason.lower()
    assert "different people" not in text and "role approvals" not in text


def test_two_role_labels_never_become_verified_at_any_band():
    for amount in (1200, 5000):
        d = _gate(amount, user_confirmed=True, approvals=BOTH)
        assert d.allowed and d.approvals_verified is False and "verified" not in d.reason.lower().replace("not verified", "")


def test_the_policy_decision_shows_the_same_distinction():
    from app import classify

    def decide(text):
        factors, tier, _ = classify.infer_factors(Domain.ECOMMERCE, text)
        return policy.evaluate(Domain.ECOMMERCE, factors, tier)

    band4 = decide("Issue a refund of $1200 to the customer")
    band5 = decide("Capture a payment of $50 for the order")
    assert band4.approval_roles == band5.approval_roles == BOTH
    assert band4.dual_approval_required is False and band5.dual_approval_required is True
    controls = " ".join(band4.baseline_controls).lower()
    assert "two role approvals" in controls and "not verified identities" in controls
    assert not any("two different people" in c.lower() for c in band4.baseline_controls)
    assert any("two different people" in c.lower() for c in band5.baseline_controls)


def test_the_http_response_carries_the_distinction():
    client = TestClient(create_app(Settings(gemini_api_key="test-key"), gateway=FakeGateway()))
    for amount, dual in ((1200, False), (5000, True)):
        body = client.post(
            "/api/actions/authorize",
            json={
                "domain": "ecommerce",
                "action": "issue_refund",
                "amount_usd": amount,
                "user_confirmed": True,
                "approvals": BOTH,
            },
        ).json()
        assert body["dual_approval_required"] is dual and body["approvals_verified"] is False and body["simulated"] is True


# ---------------------------------------------------------------- UI and documents say the same thing


def _flat(rel: str) -> str:
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


def test_the_ui_distinguishes_two_role_approvals_from_two_different_people():
    ui = _flat("app/static/app.js")
    assert "Two role approvals required." in ui and "two role labels, not two verified people" in ui
    assert "Dual approval required: two different people." in ui
    assert "Ticking two roles never proves two people approved" in ui
    assert 'p.dual_approval_required ? "; dual approval: two different people"' in ui and '"; two role approvals"' in ui


@pytest.mark.parametrize("rel", ["README.md", "docs/ARCHITECTURE.md", "docs/RESEARCH.md", "CLAUDE.md"])
def test_the_documents_state_the_distinction(rel):
    text = _flat(rel).lower().replace("*", "").replace("-", " ")  # ignore Markdown emphasis and hyphenation
    assert "two role" in text and "two different people" in text, rel
    assert re.search(r"band 4", text) and re.search(r"band 5", text), rel
    assert any(p in text for p in ("never prove", "neither is verifiable", "not verifiable", "cannot verify")), rel
