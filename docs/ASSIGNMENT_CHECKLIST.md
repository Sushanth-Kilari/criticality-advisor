# Assignment checklist: where each requirement is met and how it is checked

Every deliverable of the three tasks, the place it lives, how it is validated, and what remains weak. "Live Gemini output" means the
application's own run with a real key; nothing in this repository claims one was captured unless a file under `docs/examples/` says so.

| Requirement | Where it is implemented | Where the written answer is (no API key needed) | How it is validated | Remaining weakness |
|---|---|---|---|---|
| **Task 1**: medium-criticality e-commerce, feasibility | `app/schemas.py::DomainAssessmentLLM.feasibility`, `app/policy.py` (what may be automated) | `docs/RESEARCH.md` 1.1 and 1.6 | schema test, mocked end-to-end service test, browser smoke test | Live Gemini wording is untuned until a real key is used |
| Task 1: **exactly 5 advantages** | `advantages` field `min_length=5, max_length=5`; repair attempt, then rejection | `docs/RESEARCH.md` 1.2 | `tests/test_assignment_compliance.py`, `tests/test_service.py` | None known |
| Task 1: **exactly 5 disadvantages** | `disadvantages` field, same constraint | `docs/RESEARCH.md` 1.3 | same | None known |
| Task 1: risks and mitigation strategies | `risks`, `mitigations` (each mitigation names the risks it addresses and what enforces it: code, process or only the prompt) | `docs/RESEARCH.md` 1.4 and 1.5 | schema and service tests (cross-reference checks) | Mitigations marked "model prompt" are the weakest by design |
| Task 1: realistic about automate / confirm / restrict | `app/policy.py` ceilings, the shared approval rule, the simulated action gate | `docs/RESEARCH.md` 1.1, `docs/ARCHITECTURE.md` | `tests/test_core.py`, `tests/test_payment_capture.py`, `tests/test_approval_semantics.py` | The gate is a simulation: approvals are caller-supplied labels, not identities |
| **Task 2**: high-criticality medical, feasibility and safety | same assessment contract; medical rules in `app/policy.py`, `app/prompts.py` | `docs/RESEARCH.md` 2.1 and 2.6 | service, policy and browser tests | Synthetic data only |
| Task 2: **exactly 5 advantages and 5 disadvantages** | same constraint as Task 1 | `docs/RESEARCH.md` 2.2 and 2.3 | `tests/test_assignment_compliance.py` | None known |
| Task 2: risks and mitigations | same | `docs/RESEARCH.md` 2.4 and 2.5 | same | Same note on prompt-only controls |
| Task 2: **administrative vs clinical decision support vs autonomous decisions** | `ClinicalTier` (A, B, C) in `app/schemas.py`, `app/classify.py`, policy ceilings | `docs/RESEARCH.md` section 2 | `tests/test_assignment_compliance.py`, `tests/test_core.py` | Free-text tiering is keyword based and conservative |
| Task 2: autonomous diagnosis, prescribing, treatment selection and final triage **never permitted** | `app/policy.py` (`MEDICAL_PROHIBITED`, gate denies whatever is ticked), `app/safety.py::enforce_policy` caps model output | `docs/RESEARCH.md` 2.5 | policy, gate and compliance tests; prompt-injection tests | None known in code; the model's text is still advisory |
| Task 2: synthetic data only; screening is best effort | `app/medical_input.py`, UI notice | `README.md`, `docs/ARCHITECTURE.md` | `tests/test_medical_wording.py`, `tests/test_medical_input.py` | Regex screening cannot guarantee de-identification |
| **Task 3**: low, medium and high criticality, separately | `QuantumLevelLLM` (one call per level), `app/service.py` | `docs/RESEARCH.md` 3.1, 3.2, 3.3 | service and schema tests | Needs a key to generate live |
| Task 3: **exactly 5 comparison points per level** | `comparisons` field `min_length=5, max_length=5` | `docs/RESEARCH.md` 3.1 to 3.3 (five each) | `tests/test_assignment_compliance.py` | None known |
| Task 3: honest quantum maturity | validators forbid "better today" verdicts and unsupported maturity claims; maturity and evidence status are fields | `docs/RESEARCH.md` 3.4, `docs/EVIDENCE.md` | `tests/test_service.py`, `tests/test_docs_consistency.py` | Hardware and the literature move quickly |
| Research with verifiable sources | `app/sources.py` (38 entries, 19 peer reviewed), citations restricted to it | `docs/EVIDENCE.md` (generated) | `scripts/verify_citations.py` (DOIs against Crossref), docs-consistency tests | Some regulatory dates are disputed or one day uncertain and are labelled so |
| Gemini + LangChain genuinely used | `app/llm.py`, `app/prompts.py` | `README.md` | real `ChatGoogleGenerativeAI` client tested against a local server; `pytest -m live` | **No live Gemini call has been verified**: it needs the owner's key |
