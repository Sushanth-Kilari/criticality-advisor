"""Check every DOI in the source registry against Crossref (title, year, first author). Needs network access.

    python scripts/verify_citations.py

It verifies bibliographic existence and attribution only. It cannot tell whether a source supports a particular
sentence; that still needs a human reading the paper (each registry entry records what was and was not read).
Exit code 1 if any DOI fails to resolve or disagrees with the registry.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.sources import SOURCES  # noqa: E402


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def crossref(doi: str) -> dict:
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    request = urllib.request.Request(url, headers={"User-Agent": "citation-check/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)["message"]


def main() -> int:
    failures = 0
    checked = 0
    for source in SOURCES:
        if not source.doi:
            continue
        checked += 1
        try:
            record = crossref(source.doi)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"?? {source.id}: lookup failed ({type(exc).__name__}); not verified")
            failures += 1
            continue
        titles = [norm(t + " " + sub) for t in record.get("title", []) for sub in (record.get("subtitle") or [""])]
        year = (record.get("issued", {}).get("date-parts") or [[None]])[0][0]
        families = [norm(a.get("family", "")) for a in record.get("author", [])]
        problems = []
        wanted_title = norm(source.title)
        if not any(t and (t in wanted_title or wanted_title in t) for t in titles):
            problems.append(f"title differs (Crossref: {record.get('title')})")
        if year is None or abs(int(source.date[:4]) - int(year)) > 1:
            problems.append(f"year {source.date[:4]} vs Crossref {year}")
        first = norm(re.sub(r"[(][^)]*[)]", "", source.authors).split(",")[0].split(" and ")[0].split(" et al")[0]).split(" ")[-1]
        if families and first and not any(first in f or f in first for f in families) and "google" not in source.authors.lower():
            problems.append(f"first author '{first}' not among Crossref authors")
        print(
            ("OK " if not problems else "XX ") + f"{source.id:28s} {source.doi}" + ("" if not problems else "  <- " + "; ".join(problems))
        )
        failures += bool(problems)
    print(f"\n{checked} DOIs checked, {failures} problem(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
