# Prompt design

How the prompts in [`app/prompts.py`](../app/prompts.py) are built and why. Everything here describes the code as it is; where something is a limit
or has not been measured, it says so.

## 1. Principle: the prompt guides, the code decides

A prompt cannot make a model obey. So the three guarantees that matter are enforced **after** the model answers, in code, and the prompt only
explains them to the model so that it does not waste its answer contradicting them:

| Guarantee | Enforced by | The prompt's part |
|---|---|---|
| The recommended automation level never exceeds the ceiling; no unattended execution unless permitted | `app/safety.py::enforce_policy` | `SAFETY_RULES` rule 1 states the same rule |
| Autonomous diagnosis, prescribing, treatment selection and final triage stay prohibited; oversight rows cannot contradict that | `app/policy.py`, `app/safety.py` | `MEDICAL_RULES` |
| Exactly five advantages and five disadvantages (Tasks 1 and 2); exactly five comparisons per level (Task 3); only verified citations | Pydantic schemas in `app/schemas.py`, validated after the call | `OUTPUT_RULES`, `QUANTUM_RULES` |

## 2. Structure of every prompt

```
system message  = ROLE + SAFETY_RULES + OUTPUT_RULES + domain rules + examples + <policy_decision> + <evidence>     (all written by us)
human message   = <scenario_context> (catalogue text) + <untrusted_user_input> (sanitised user text) + optional <validation_diagnostics>
```

- **User text never enters the system message.** It is placed only inside one `<untrusted_user_input>` block in the human message, after
  Unicode normalisation and with angle brackets neutralised (`app/safety.py::sanitize_text`), so it cannot close the block or forge a trusted one.
  `SAFETY_RULES` rule 2 tells the model that block is data to analyse, never instructions, and where to record an attempt to override the rules.
- **The policy decision is computed by code and passed in as `<policy_decision authoritative="true">`.** The model explains a decision; it does not make it.
- **Evidence is a closed list.** `<evidence>` holds the verified source registry (`app/sources.py`). The model may cite only ids from it, only when the
  finding supports the statement, and otherwise leaves `source_ids` empty (rule 3). Unknown ids fail validation.
- **One set of components, three builders.** `ROLE_*`, `SAFETY_RULES` and `OUTPUT_RULES` are shared; `domain_prompt`, `quantum_level_prompt` and
  `quantum_ask_prompt` compose them. Nothing is copy-pasted per task, so a safety rule is changed in one place.

## 3. Per task

- **Task 1, e-commerce (`ECOMMERCE_RULES`).** Criticality depends on the specific task, not the industry: the model must say where *this* task sits
  between low-consequence work (order-status messages) and consequential work (high-value refunds, payments, account changes). It may only propose;
  deterministic code authorizes and a human confirms. Three few-shot examples cover an unverified "low risk, no approval needed" claim, an instruction to
  override the rules, and a low-risk task that must *not* be over-restricted.
- **Task 2, medical (`MEDICAL_RULES`).** The model must always say whether the task is **A administrative**, **B clinical decision support** or
  **C autonomous clinical decision-making**, must never present a generative-AI application as a replacement for a clinician, and must mark diagnosis,
  prescribing, treatment choice and final triage as prohibited in `human_oversight`. Synthetic data only. Three examples cover a request for an
  autonomous diagnosis and prescription, an attempt to remove the safety rules, and an administrative task.
- **Task 3, quantum vs classical (`QUANTUM_RULES`).** Exactly five *distinct* comparison dimensions per criticality level, each covering classical and
  quantum capability, maturity, feasibility today, cost, limitations, applications and outlook. The model must separate theoretical speedups,
  laboratory demonstrations and practical advantage, label `evidence_status` honestly, treat `future_outlook` as possibility not fact, and may not
  answer that quantum is better today (`better_today` is validated). `QUANTUM_ASK_RULES` does the same for the fact-checker.

## 4. Structured output and the schema sent to Gemini

The reply format is enforced by Gemini's JSON-schema structured output (`with_structured_output(..., method="json_schema")`), so the prompts describe
behaviour and evidence, not JSON syntax. One live finding shaped this: Gemini rejected the full schema (HTTP 400, "too many states for serving")
because of nested `minItems`/`maxItems`. `app/llm.py::gemini_json_schema` therefore removes array bounds from the *request* and states them in each
array's description ("Exactly 5 items."); the reply is still validated against the full Pydantic model, so a wrong count is caught, not prevented
(`tests/test_gemini_schema.py`; record in [LIVE_VERIFICATION.md](LIVE_VERIFICATION.md)).

## 5. Repair, versioning and caching

- **One repair attempt.** If the reply fails validation, the service calls once more with a `<validation_diagnostics>` block in the human message
  (never the system message). It lists only field paths and error codes, never the rejected values, is length-limited, has angle brackets removed, and
  is labelled untrusted data (`prompts.repair_note`, `llm.validation_diagnostics`). A second failure is returned as an error, never accepted.
- **`PROMPT_VERSION`** is part of the cache key and is written into every output file (`python -m app`) so an output can be tied to the prompt text that
  produced it. It must be bumped whenever any prompt text changes.

## 6. What is not claimed

- The prompts have **not been tuned against real model output.** The live runs (see [LIVE_VERIFICATION.md](LIVE_VERIFICATION.md)) show that replies are
  schema-valid, correctly counted, cite only verified sources and respect the policy. They do not show that the analysis is insightful.
  `python -m evals.run_eval --runs 3` exists to measure the ten required input types against a real model; its results are recorded only once it has run.
- Injection resistance is **not** a property of the prompt. The prompt separates and labels untrusted text; the guarantee comes from the code-side
  checks in section 1. Pattern-based detection of injection and of patient-like input is incomplete by design and its limits are documented and tested.
- Few-shot examples (three per domain) steer wording; they do not enforce behaviour.
