"""Capture real screenshots of the RUNNING application into docs/screenshots/.

Usage (start the server first, in another terminal):
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
    python scripts/capture_screenshots.py                      # http://127.0.0.1:8000 -> docs/screenshots
    python scripts/capture_screenshots.py --url http://127.0.0.1:8765 --out docs/screenshots

What it shows: the interface and the DETERMINISTIC safety engine (policy checks and the simulated action gate), which need no
Gemini key. It never calls Gemini and never fabricates model output. To capture a real Gemini analysis, run the server with
your own GEMINI_API_KEY and pass --with-gemini: that mode clicks "Analyse with Gemini" and saves the page exactly as returned,
but it exits with an error (and saves nothing) if the server reports that Gemini is not configured.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

from playwright import sync_api

ROOT = Path(__file__).resolve().parent.parent


def _launch(p):
    errors = []
    for options in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
        try:
            return p.chromium.launch(headless=True, **options)
        except Exception as exc:
            errors.append(f"{options or 'bundled chromium'}: {str(exc).splitlines()[0][:100]}")
    sys.exit("No browser could be launched: " + " | ".join(errors))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=str(ROOT / "docs" / "screenshots"))
    parser.add_argument("--with-gemini", action="store_true", help="also capture a real Gemini analysis (needs a configured server)")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    try:
        with urllib.request.urlopen(f"{args.url}/api/health", timeout=10) as r:
            health = json.load(r)
    except OSError as exc:
        sys.exit(f"Cannot reach {args.url}: {exc}. Start the server first (see the docstring).")

    with sync_api.sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
        page.goto(f"{args.url}/#ecommerce")
        page.wait_for_selector("#panel-ecommerce .quick button")

        # Task 1: the 1,200 USD refund example, instant policy check
        panel = page.locator("#panel-ecommerce")
        panel.get_by_role("button", name="1,200 USD refund").click()
        panel.get_by_text("computed by code, not by the model").wait_for()
        page.screenshot(path=str(out / "01-task1-ecommerce-policy.png"), full_page=True)

        # Task 2: autonomous diagnosis is never permitted
        page.goto(f"{args.url}/#medical")
        panel = page.locator("#panel-medical")
        panel.get_by_role("button", name="C: autonomous diagnosis").click()
        panel.get_by_text("computed by code, not by the model").wait_for()
        page.screenshot(path=str(out / "02-task2-medical-autonomous-diagnosis.png"), full_page=True)

        # Risk engine: the simulated action gate refuses a bare confirmation for a refund
        page.goto(f"{args.url}/#engine")
        panel = page.locator("#panel-engine")
        panel.locator("#gate-action").select_option("issue_refund")
        panel.locator("#gate-amount").fill("18")
        panel.locator("#gate-confirm").check()
        panel.get_by_role("button", name="Check authorization").click()
        panel.get_by_text("Blocked until approved").wait_for()
        page.screenshot(path=str(out / "03-risk-engine-action-gate.png"), full_page=True)

        if args.with_gemini:
            if not health.get("gemini_configured"):
                browser.close()
                sys.exit("--with-gemini needs a server started with GEMINI_API_KEY; nothing was captured for Gemini.")
            page.goto(f"{args.url}/#ecommerce")
            panel = page.locator("#panel-ecommerce")
            panel.get_by_role("button", name="1,200 USD refund").click()
            panel.get_by_role("button", name="Analyse with Gemini").click()
            panel.get_by_text("Five advantages").wait_for(timeout=180_000)
            page.screenshot(path=str(out / "04-task1-gemini-analysis.png"), full_page=True)
        browser.close()

    print(f"Saved screenshots to {out} (server model: {health.get('model')}, gemini_configured: {health.get('gemini_configured')})")


if __name__ == "__main__":
    main()
