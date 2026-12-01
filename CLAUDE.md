# Notes for Claude Code: criticality-advisor

Hackathon app ("Automate your prompts with Gemini LLMs"). Read `README.md` and `docs/ARCHITECTURE.md` first.

## Commands
```powershell
.\.venv\Scripts\python.exe -m pytest                 # everything that needs no API key (includes the browser smoke tests if a browser exists)
.\.venv\Scripts\python.exe -m pytest -m "not browser"
.\.venv\Scripts\python.exe -m pytest -m live         # live Gemini smoke tests (needs GEMINI_API_KEY)
.\.venv\Scripts\python.exe -m ruff check . ; .\.venv\Scripts\python.exe -m ruff format --check .
node --check app/static/app.js
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
python scripts/export_evidence.py                    # regenerate docs/EVIDENCE.md after editing app/sources.py
python scripts/verify_citations.py                   # DOIs vs Crossref (network)
```

## Git workflow rules (the repository owner controls all Git operations)
1. **Never push automatically.** Give the owner the push commands; the owner runs them.
2. **Never commit automatically.** Prepare changes and recommend a commit message; commit only when the owner explicitly asks in that message.
3. **Never rewrite Git history without permission.** No `--amend`, `rebase`, `reset`, `filter-repo`, force-push or other destructive operation unless the owner explicitly authorizes that specific operation.
4. **Never manually add Claude co-author trailers.** No `Co-Authored-By: Claude`, no `noreply@anthropic.com`, no `Claude-Session:` trailer, no "Generated with Claude Code" line in commits, PR descriptions or files.
5. **Always inspect the commit message before recommending a push**, and check outgoing commits for those markers (see below). If any is found, stop and report it; never silently rewrite history.
6. **Keep the Git author identity configured to the actual repository owner** (`user.name` / `user.email` as already configured). Never use a fake identity, a fabricated email or someone else's GitHub identity.

Read-only Git commands (`status`, `diff`, `log`, `show`, `config --get`) are fine.

Pre-push check the owner (or Claude, read-only) can run:
```powershell
git log origin/main..HEAD --format=%B | Select-String -Pattern 'Co-Authored-By','noreply@anthropic.com','Claude-Session','Generated with Claude Code'
```
(For a first push, when `origin/main` does not exist yet, use `git log --format=%B`.) No output means clean.

Also before the first push, scan the history itself for key-shaped test values (early local commits contain some; see the audit notes): `git log -p --all | Select-String -Pattern 'AIza[0-9A-Za-z_-]{20,}'`. If anything matches, stop and report it; the owner decides how to clean history.

## Project rules
- Safety decisions live in code (`app/policy.py`, `app/safety.py`); prompts only explain. Never let model output change a ceiling, prohibition or approval.
- **Resilience rules.** Retry only transient failures (`llm.is_transient`); an upstream 400 is a server defect (`upstream_rejected_request`), never the user's fault; never catch `CancelledError`; every analysis runs inside the deadline; a failed or cancelled computation is never cached; a partial report says `partial` and invents nothing. `scripts/mutation_check.py` must keep catching all 19 deliberate defects (it first requires a green baseline). Free-text classification fails closed for unknown custom wording but is only a keyword reader: never claim it catches every risky wording. `API_ACCESS_TOKEN` is a deployment secret, not user authentication; never present it as identity. Our own `AdvisorError`s must never be classed as provider faults (`llm.is_transient`). Metrics names are a fixed set (`app/metrics.py`): never put user content, keys or headers in a metric, a log line or an error body.
- **One approval rule.** `policy.approval_roles_for_band` is used by both `policy.evaluate` and `policy.authorize_action`. Never add a second definition; the gate must never be looser than the policy (`tests/test_core.py` enforces it). The action gate is a simulation: never present caller-supplied approvals as verified identities, and never add real payment or refund execution. Keep the band semantics distinct: band 4 = two role approvals, band 5 = the same roles plus the stated two-different-people rule (`dual_approval_required`); neither is verifiable here.
- **Medical module:** built-in synthetic scenarios and generic task descriptions only. Common, pattern-matched patient identifiers and patient-record-style inputs are rejected before a model call. This is best-effort screening, not guaranteed de-identification. (`app/medical_input.py`). Never weaken that for usability, never claim regex screening or redaction makes text anonymous, and never imply every identifier is caught. Never allow autonomous diagnosis, prescribing, treatment selection or final triage.
- **Money:** amounts keep their currency (`app/money.py`); never treat INR, EUR, GBP or an unknown currency as USD. `ActionRequest.amount_usd` is USD-only.
- **Gemini errors:** classify retryable faults for BOTH `httpx2` (the google-genai default) and `httpx` exception namespaces; test with the real client against a local server (`tests/test_gemini_transport.py`), never with invented exception names. Repair diagnostics must stay value-free (`llm.validation_diagnostics`).
- Cite only ids in `app/sources.py`; after editing it run `python scripts/export_evidence.py` and `python scripts/verify_citations.py`. Keep the QJE and NBER versions of a study separate. Bump `PROMPT_VERSION` in `app/prompts.py` when prompt text changes.
- **No secrets, and no key-shaped literals even in tests.** Generate fake keys at runtime (`tests/conftest.py::fake_google_key`). Keys come only from `.env` (git-ignored). `tests/test_secret_scan.py` scans the whole repo including tests.
- When editing files from a shell, write regex-heavy files with the file-writing tool, not a shell heredoc: backslash sequences such as `\b` can be silently mangled.
- Be honest about what is verified: see `docs/LIVE_VERIFICATION.md` for exactly which live Gemini runs passed; never claim more (on the current gateway all four live tests passed only on `gemini-3.5-flash-lite` (first in two runs, then together in one run on 1 December); `gemini-3.6-flash` was not re-verified; the consolidated report and the Task 1 and Report pages of the UI ran live once on 1 December (partial first because of a Google 503, then complete); the other UI pages, the token flow and file downloads were not).
