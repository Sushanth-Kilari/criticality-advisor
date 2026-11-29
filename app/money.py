"""Currency-aware amount parsing and financial-impact banding.

The amount and its currency always travel together. There is deliberately **no live FX
dependency**: each supported currency has its own documented band thresholds instead of a
conversion. Currencies the code does not recognise, and amounts with no currency at all, are
never silently treated as USD: they are banded with the strictest supported thresholds and the
caller is told why.

Supported: USD, INR, EUR, GBP.  ``$`` is read as US dollars (``C$``, ``A$`` and friends are
unsupported markers, so they fall back to the strict rule).  Amounts are parsed from untrusted
text; the result only ever *raises* the financial factor, it is never used to execute anything.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

SUPPORTED_CURRENCIES = ("USD", "INR", "EUR", "GBP")

# Upper bound of financial-impact bands 1..4 in each currency; anything above is band 5.
# These are planning thresholds, NOT exchange rates and not financial advice. They approximate
# 1 EUR = 1.1 USD, 1 GBP = 1.25 USD and 1 USD = 80 INR, rounded in the direction that puts an
# amount in the same or a *higher* band than its USD equivalent. Review before real use.
BAND_LIMITS: dict[str, tuple[int, int, int, int]] = {
    "USD": (25, 100, 500, 2_000),
    "EUR": (22, 90, 450, 1_800),
    "GBP": (20, 80, 400, 1_600),
    "INR": (2_000, 8_000, 40_000, 160_000),
}

_MARKERS: dict[str, str] = {  # marker (lower case) -> supported currency
    "$": "USD",
    "us$": "USD",
    "usd": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "₹": "INR",
    "rs": "INR",
    "rs.": "INR",
    "inr": "INR",
    "rupee": "INR",
    "rupees": "INR",
    "€": "EUR",
    "eur": "EUR",
    "euro": "EUR",
    "euros": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "pound": "GBP",
    "pounds": "GBP",
}

# Other ISO codes recognised only so they can be flagged "unsupported" (never guessed as USD).
_OTHER_CODES = (
    "CAD",
    "AUD",
    "NZD",
    "JPY",
    "CNY",
    "CHF",
    "SGD",
    "AED",
    "SAR",
    "KRW",
    "BRL",
    "MXN",
    "ZAR",
    "RUB",
    "SEK",
    "NOK",
    "DKK",
    "PLN",
    "TRY",
    "THB",
    "IDR",
    "MYR",
    "PHP",
    "HKD",
    "BDT",
    "PKR",
    "LKR",
    "NPR",
)
_CODES = "|".join((*SUPPORTED_CURRENCIES, *_OTHER_CODES))
_WORDS = "dollars?|rupees?|euros?|pounds?"
_NUM = r"\d[\d.,]*\d|\d"
_PREFIX = re.compile(rf"(?<![A-Za-z])(US\$|CA\$|AU\$|NZ\$|C\$|A\$|{_CODES}|Rs\.?|[$₹€£¥])\s?({_NUM})", re.IGNORECASE)
_SUFFIX = re.compile(rf"({_NUM})\s?({_CODES}|{_WORDS})\b", re.IGNORECASE)
_BARE = re.compile(
    r"\b(?:refund(?:ed|s)?|pay(?:ment|ments|ing)?|charge[ds]?|transfer(?:red)?|credit|reimburse\w*|amount|total|"
    r"price|worth|costs?)\b"
    r"(?:\s+(?:of|for|is|was|about|around|approximately|approx\.?|the|a|an|=))*\s*:?\s*(" + _NUM + r")"
    r"(?!\s*(?:%|x\b|items?|units?|pieces?|pcs|cards?|orders?|tickets?|times|days|hours|years|months))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str | None  # one of SUPPORTED_CURRENCIES, or None when missing / unsupported
    marker: str  # what the text actually said ("" when there was none)

    @property
    def ambiguous(self) -> bool:
        return self.currency is None


def parse_number(raw: str) -> Decimal | None:
    """Parse '1,200.50', '1.200,50', '₹1,20,000', '1.200' into a Decimal; None if it is not a number.

    A lone dot followed by exactly three digits ('1.200') is read as a thousands separator, i.e. the
    *larger* value, because money rarely has three decimals and under-reading would lower the band.
    """
    s = raw.strip().rstrip(".,")
    if not s or not s[0].isdigit():
        return None
    if "," in s and "." in s:
        decimal_sep = "," if s.rfind(",") > s.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        s = s.replace(thousands, "").replace(decimal_sep, ".")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = head.replace(",", "") + ("." + tail if len(tail) in (1, 2) and "," not in head else tail)
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rpartition(".")[2]) == 3):
        s = s.replace(".", "")
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return value if value >= 0 else None


def _currency_for(marker: str) -> str | None:
    """Supported currency for a marker, or None for recognised-but-unsupported codes (CAD, JPY, C$ ...)."""
    return _MARKERS.get(marker.lower())


def extract_money(text: str) -> list[Money]:
    """Every amount in the text, with its currency (or None when absent/unsupported)."""
    found: list[Money] = []
    taken: list[tuple[int, int]] = []

    def free(span: tuple[int, int]) -> bool:
        return all(span[1] <= a or span[0] >= b for a, b in taken)

    for m in _PREFIX.finditer(text):
        value = parse_number(m.group(2))
        if value is not None and free(m.span()):
            found.append(Money(value, _currency_for(m.group(1)), m.group(1)))
            taken.append(m.span())
    for m in _SUFFIX.finditer(text):
        value = parse_number(m.group(1))
        if value is not None and free(m.span()):
            found.append(Money(value, _currency_for(m.group(2)), m.group(2)))
            taken.append(m.span())
    for m in _BARE.finditer(text):
        value = parse_number(m.group(1))
        if value is not None and free(m.span(1)):
            found.append(Money(value, None, ""))
            taken.append(m.span(1))
    return found


def band(amount: Decimal | float | int, currency: str) -> int:
    """Financial-impact band 1..5 for an amount in a *supported* currency."""
    limits = BAND_LIMITS[currency]
    value = Decimal(str(amount))
    return next((i + 1 for i, lim in enumerate(limits) if value <= lim), 5)


def band_of(money: Money) -> int:
    """Band for one amount. Missing/unsupported currency -> the strictest band across supported currencies."""
    if money.currency is not None:
        return band(money.amount, money.currency)
    return max(band(money.amount, c) for c in SUPPORTED_CURRENCIES)


@dataclass(frozen=True)
class FinancialReading:
    band: int  # 1 when no amount was found
    amounts: tuple[Money, ...]
    notes: tuple[str, ...]


def read_financials(text: str) -> FinancialReading:
    amounts = extract_money(text)
    if not amounts:
        return FinancialReading(1, (), ())
    notes: list[str] = []
    top = 1
    for money in amounts:
        b = band_of(money)
        top = max(top, b)
        shown = f"{money.amount:,.2f}".rstrip("0").rstrip(".")
        if money.ambiguous:
            why = f"unsupported currency '{money.marker}'" if money.marker else "no currency"
            notes.append(
                f"Amount {shown} has {why} (supported: {', '.join(SUPPORTED_CURRENCIES)}), so the strictest thresholds "
                f"were applied (financial band {b}). State the currency to get an exact band."
            )
        else:
            notes.append(f"Amount {shown} {money.currency} was banded with {money.currency} thresholds (financial band {b}).")
    return FinancialReading(top, tuple(amounts), tuple(notes))
