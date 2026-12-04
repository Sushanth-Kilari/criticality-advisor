"""The documentation must match the code (counts and references can drift).

These tests fail when a source id is renamed but a document still cites the old one, when source counts in the prose no
longer match the registry, when EVIDENCE.md is stale, or when a retired metric name comes back.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from app.sources import SOURCES, all_source_ids

ROOT = Path(__file__).resolve().parent.parent
DOCS = [
    ROOT / "README.md",
    ROOT / "docs" / "RESEARCH.md",
    ROOT / "docs" / "EVIDENCE.md",
    ROOT / "docs" / "ARCHITECTURE.md",
    ROOT / "CLAUDE.md",
]
ID_WITH_YEAR = re.compile(r"`([a-z0-9]+(?:-[a-z0-9]+)*-(?:19|20)\d\d)`")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_every_source_id_a_document_cites_exists_in_the_registry(doc):
    cited = set(ID_WITH_YEAR.findall(_read(doc)))
    assert cited - all_source_ids() == set(), f"{doc.name} cites ids that are not in app/sources.py"


def test_source_counts_in_the_prose_match_the_registry():
    total = len(SOURCES)
    peer = sum(s.kind.startswith("peer_reviewed") for s in SOURCES)
    for doc in DOCS:
        text = _read(doc)
        for n in re.findall(r"\b(\d+) (?:verified )?sources\b", text):
            assert int(n) == total, f"{doc.name}: says {n} sources, registry has {total}"
        for n in re.findall(r"\b(\d+) (?:are )?peer[- ]reviewed", text):
            assert int(n) == peer, f"{doc.name}: says {n} peer reviewed, registry has {peer}"


def test_evidence_md_is_generated_from_the_current_registry():
    spec = importlib.util.spec_from_file_location("export_evidence", ROOT / "scripts" / "export_evidence.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert _read(ROOT / "docs" / "EVIDENCE.md") == module.render(), "run: python scripts/export_evidence.py"


def test_every_registry_entry_records_its_limitations_and_evidence_type():
    for s in SOURCES:
        assert len(s.limitations) > 40 and len(s.key_finding) > 40 and s.kind and s.url.startswith("https://"), s.id


def test_retired_names_and_superseded_editions_are_not_used_as_current():
    ids = all_source_ids()
    assert {"owasp-llm-2025", "maxcut-benchmark-2024", "google-echoes-2025"}.isdisjoint(ids)
    for path in [ROOT / "app" / "static" / "app.js", ROOT / "app" / "report.py", ROOT / "app" / "policy.py", ROOT / "README.md"]:
        text = _read(path)
        assert "Residual risk at proposed autonomy" not in text and "residual_risk_score" not in text, path.name
    readme = _read(ROOT / "README.md")
    assert "LLM06 Excessive Agency" not in readme and "LLM01:2025" not in readme


def test_the_summary_figures_for_the_two_versions_of_the_productivity_study_are_not_mixed():
    published = next(s for s in SOURCES if s.id == "brynjolfsson-2025")
    working = next(s for s in SOURCES if s.id == "brynjolfsson-nber-2023")
    assert "5,172" in published.key_finding and "15%" in published.key_finding and "5,179" not in published.key_finding
    assert "5,179" in working.key_finding and "14%" in working.key_finding and "34%" in working.key_finding
    assert working.kind == "working_paper" and published.kind.startswith("peer_reviewed")
    assert published.doi == "10.1093/qje/qjae044"


def test_the_maxcut_entry_describes_the_published_paper_not_the_old_preprint_claims():
    maxcut = next(s for s in SOURCES if s.id == "dupont-maxcut-2025")
    assert maxcut.kind == "peer_reviewed_experiment" and maxcut.doi == "10.1103/PhysRevApplied.23.014045"
    text = maxcut.key_finding.lower()
    assert "gurobi" in text and "burer-monteiro" in text and "simulated annealing" in text and "3-regular" in text
    assert "qaoa" not in text and "greedy" not in text and "depth" not in text


def test_quantum_echoes_sources_are_kept_separate_and_no_molecular_speedup_is_claimed():
    nature = next(s for s in SOURCES if s.id == "google-echoes-nature-2025")
    blog = next(s for s in SOURCES if s.id == "google-echoes-blog-2025")
    nmr = next(s for s in SOURCES if s.id == "zhang-nmr-2025")
    assert nature.kind == "peer_reviewed_experiment" and blog.kind == "vendor_announcement" and nmr.kind == "preprint"
    assert "13,000" in blog.key_finding and "13,000" not in nature.key_finding and "13,000" not in nmr.key_finding
    assert "not yet beyond classical" in blog.key_finding or "not yet beyond classical" in nmr.limitations
    for s in (nature, blog, nmr):
        assert "speedup for molecular" not in s.key_finding.lower()


def test_the_tests_readme_names_every_test_file_and_its_links_exist():
    """tests/README.md tells a reader which layers use real components; a new test file must be placed in a layer."""
    import re
    from pathlib import Path

    here = Path(__file__).resolve().parent
    text = (here / "README.md").read_text(encoding="utf-8")
    missing = sorted(p.name for p in here.glob("test_*.py") if f"`{p.name}`" not in text)
    assert not missing, f"tests/README.md does not place these files in a layer: {missing}"
    for target in re.findall(r"\]\((\.\./[^)#]+)\)", text):
        assert (here / target).exists(), target
    assert "cannot prove what Google will actually reply" in " ".join(text.split())
    assert "tests/README.md" in (here.parent / "README.md").read_text(encoding="utf-8")
