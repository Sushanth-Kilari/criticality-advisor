"""Generate docs/EVIDENCE.md from the verified source registry (single source of truth).

    python scripts/export_evidence.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.sources import SOURCES  # noqa: E402

KIND_NOTE = {
    "peer_reviewed_experiment": "Peer-reviewed empirical study",
    "peer_reviewed_review": "Peer-reviewed review",
    "peer_reviewed_perspective": "Peer-reviewed perspective (expert argument with evidence)",
    "peer_reviewed_theory": "Peer-reviewed theory (proofs / theoretical analysis, some with small experiments)",
    "preprint": "Preprint (not peer reviewed)",
    "regulatory_guidance": "Regulatory or intergovernmental guidance",
    "law_or_regulation": "Law or regulation",
    "standard_or_framework": "Standard or voluntary framework",
    "official_documentation": "Official product documentation",
    "legal_decision": "Legal decision",
    "institutional_report": "Institutional report (OECD)",
    "vendor_announcement": "Vendor announcement",
}


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def main() -> None:
    peer = sum(s.kind.startswith("peer_reviewed") for s in SOURCES)
    lines = [
        "# Evidence records",
        "",
        "Generated from `app/sources.py` by `scripts/export_evidence.py`; do not edit by hand.",
        f"{len(SOURCES)} sources, of which {peer} are peer reviewed. Each record states the claim the source supports, "
        "the kind of evidence, the date, the key finding, its limitations and why it matters for this application.",
        "",
        "| ID | Evidence type | Date | Claim supported (key finding) | Limitations | Relevance | Link |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in SOURCES:
        doi = f" DOI {s.doi}" if s.doi else ""
        lines.append(
            f"| `{s.id}` | {KIND_NOTE[s.kind]} | {cell(s.date)} | **{cell(s.authors)}**, {cell(s.title)} ({cell(s.venue)}).{doi} "
            f"{cell(s.key_finding)} | {cell(s.limitations)} | {cell(s.relevance)} | <{s.url}> |"
        )
    out = ROOT / "docs" / "EVIDENCE.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(SOURCES)} sources, {peer} peer reviewed)")


if __name__ == "__main__":
    main()
