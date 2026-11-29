"""Third audit: the OWASP 2026 release day is disputed between official surfaces (3 vs 4 August), so none may be asserted.

The year, version, status, official URL and the ten 2026 identifiers stay accurate.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.sources import SOURCES

ROOT = Path(__file__).resolve().parent.parent
OWASP = next(s for s in SOURCES if s.id == "owasp-llm-2026")
IDS = {
    "LLM01 Prompt Injection",
    "LLM02 Sensitive Information Disclosure",
    "LLM03 Excessive Agency",
    "LLM04 Supply Chain",
    "LLM05 Data and Model Poisoning",
    "LLM06 Unbounded Consumption",
    "LLM07 Misinformation",
    "LLM08 Hidden Context Exposure",
    "LLM09 Vector and Embedding Weaknesses",
    "LLM10 Improper Output Handling",
}


def test_the_registry_records_the_year_only_and_no_exact_release_day():
    assert OWASP.date == "2026"
    assert not re.search(r"\d{4}-\d{2}-\d{2}", OWASP.date)


def test_the_official_url_status_and_all_ten_2026_identifiers_are_preserved():
    assert OWASP.url == "https://genai.owasp.org/top-10-for-llm-applications-2026/"
    assert "Published" in OWASP.venue and "2026" in OWASP.title
    for item in IDS:
        assert item in OWASP.key_finding, item


def test_no_document_or_registry_text_asserts_a_specific_release_day_as_fact():
    claim = re.compile(r"(released|release date|published|dated)\s+(on\s+)?(3|4)\s+august\s+2026|august\s+(3|4),\s+2026\s*\(release", re.I)
    for path in (ROOT / "README.md", ROOT / "docs" / "RESEARCH.md", ROOT / "docs" / "ARCHITECTURE.md", ROOT / "docs" / "EVIDENCE.md"):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert not claim.search(text), f"{path.name} states an OWASP release day"
    assert not claim.search(" ".join([OWASP.venue, OWASP.limitations, OWASP.key_finding]))


def test_the_discrepancy_is_disclosed_rather_than_hidden():
    text = " ".join([OWASP.limitations, OWASP.venue]).lower()
    assert "deliberately not recorded" in text or "deliberately not stated" in text
    assert "3 august" in text and "4 august" in text
