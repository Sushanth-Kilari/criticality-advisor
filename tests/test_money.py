"""Currency handling (audit 4.4): amount and currency travel together; INR is never silently USD."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app import classify, money, policy
from app.schemas import AutomationLevel, Domain


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1,200.50", "1200.50"),
        ("1.200,50", "1200.50"),
        ("1,20,000", "120000"),
        ("20,000", "20000"),
        ("1.200", "1200"),
        ("12.5", "12.5"),
        ("12,5", "12.5"),
        ("0", "0"),
        ("1,234,567", "1234567"),
    ],
)
def test_number_formats(raw, expected):
    assert money.parse_number(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "abc", ".5", "-4"])
def test_non_numbers_rejected(raw):
    assert money.parse_number(raw) is None


@pytest.mark.parametrize(
    "text,currency,amount",
    [
        ("Refund $1,200.50 now", "USD", "1200.50"),
        ("refund of 18 USD", "USD", "18"),
        ("refund 2,000 dollars", "USD", "2000"),
        ("refund ₹20,000", "INR", "20000"),
        ("Rs. 900 refund", "INR", "900"),
        ("20,000 INR", "INR", "20000"),
        ("pay €1.200,50 to supplier", "EUR", "1200.50"),
        ("50 euros", "EUR", "50"),
        ("charge £450", "GBP", "450"),
        ("450 GBP", "GBP", "450"),
    ],
)
def test_each_supported_currency_is_recognised_with_its_amount(text, currency, amount):
    found = money.extract_money(text)
    assert len(found) == 1 and found[0].currency == currency and found[0].amount == Decimal(amount)


def test_inr_is_not_banded_as_usd():
    """Audit finding: the old parser turned 20,000 rupees into 20,000 (USD) -> band 5. It is band 3 in INR."""
    inr = money.read_financials("Refund ₹20,000 to the customer")
    usd = money.read_financials("Refund $20,000 to the customer")
    assert inr.band == 3 and usd.band == 5
    assert "INR" in inr.notes[0] and "USD" in usd.notes[0]


@pytest.mark.parametrize("currency", money.SUPPORTED_CURRENCIES)
def test_band_boundaries_per_currency(currency):
    lim = money.BAND_LIMITS[currency]
    assert lim == tuple(sorted(lim))
    for i, bound in enumerate(lim):
        assert money.band(bound, currency) == i + 1  # the upper bound belongs to its own band
        assert money.band(bound + Decimal("0.01"), currency) == i + 2
    assert money.band(10**9, currency) == 5


def test_thresholds_never_band_an_amount_lower_than_its_usd_equivalent():
    """The documented approximate rates err towards the higher band for every currency."""
    approx_usd_per_unit = {"USD": 1.0, "EUR": 1.1, "GBP": 1.25, "INR": 1 / 80}
    for currency, rate in approx_usd_per_unit.items():
        for i, bound in enumerate(money.BAND_LIMITS[currency]):
            usd_equivalent = bound * rate
            assert usd_equivalent <= money.BAND_LIMITS["USD"][i] + 1e-9, (currency, i)


def test_missing_currency_uses_the_strictest_thresholds_and_says_so():
    r = money.read_financials("Refund 500 to the customer")
    assert r.amounts[0].currency is None and r.band == 4  # strictest list (GBP) puts 500 in band 4
    assert "no currency" in r.notes[0] and "strictest" in r.notes[0]


@pytest.mark.parametrize("text", ["Refund CAD 500", "pay C$500", "charge JPY 500"])
def test_unsupported_currency_is_never_guessed_as_usd(text):
    r = money.read_financials(text)
    assert r.amounts[0].currency is None and r.band >= 4 and "unsupported currency" in r.notes[0]


def test_mixed_currencies_take_the_highest_band():
    assert money.read_financials("Rs. 900 and $1,200 and EUR 10").band == 4


@pytest.mark.parametrize(
    "text", ["SKU 12345 refund order 998877", "40 gift cards for 6 accounts", "no money here", "version 3.2 ships in 2026"]
)
def test_identifiers_and_counts_are_not_mistaken_for_money(text):
    assert money.read_financials(text).amounts == () or money.read_financials(text).band == 1


def test_classifier_uses_currency_aware_bands():
    inr_f, _, inr_notes = classify.infer_factors(Domain.ECOMMERCE, "Issue a refund of ₹20,000")
    usd_f, _, _ = classify.infer_factors(Domain.ECOMMERCE, "Issue a refund of $20,000")
    assert inr_f.financial_impact == 3  # about 250 USD: band 3, not band 5 as it was when INR was read as USD
    assert usd_f.financial_impact == 5
    assert any("INR" in n for n in inr_notes)


def test_inr_refund_text_gets_the_same_approval_path_as_its_usd_equivalent():
    inr_f, tier, _ = classify.infer_factors(Domain.ECOMMERCE, "Refund ₹100,000 for a damaged laptop")
    usd_f, _, _ = classify.infer_factors(Domain.ECOMMERCE, "Refund $1,250 for a damaged laptop")
    p_inr, p_usd = policy.evaluate(Domain.ECOMMERCE, inr_f, tier), policy.evaluate(Domain.ECOMMERCE, usd_f, tier)
    assert p_inr.max_automation_level == p_usd.max_automation_level == AutomationLevel.HUMAN_APPROVAL
    assert p_inr.approval_roles == p_usd.approval_roles == ["support_lead", "finance_approver"]
