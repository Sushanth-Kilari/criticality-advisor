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
| Exactly five advantages and five disadvantages (Tasks 1 and 2); exactly five comparisons per level (Task 3); only verified citations | Pydantic schemas in `app/schemas.py`, validated after the call | `OUTPUT_RULES`, `DOMAIN_COUNT_RULES`, `QUANTUM_RULES` |

## 2. Structure of every prompt

```
system message  = ROLE + SAFETY_RULES + OUTPUT_RULES (+ DOMAIN_COUNT_RULES for Tasks 1 and 2) + domain rules + examples + <policy_decision> + <evidence>     (all written by us)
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

- Apart from the single change in section 7, the prompts have **not been tuned against real model output.** The live runs (see [LIVE_VERIFICATION.md](LIVE_VERIFICATION.md)) show that replies are
  schema-valid, correctly counted, cite only verified sources and respect the policy. They do not show that the analysis is insightful.
  `python -m evals.run_eval --runs 3` exists to measure the ten required input types against a real model; its results are recorded only once it has run.
- Injection resistance is **not** a property of the prompt. The prompt separates and labels untrusted text; the guarantee comes from the code-side
  checks in section 1. Pattern-based detection of injection and of patient-like input is incomplete by design and its limits are documented and tested.
- Few-shot examples (three per domain) steer wording; they do not enforce behaviour.

## 7. The one change made on evaluation evidence

`python -m evals.run_eval --runs 3` (10 cases x 3 runs, `gemini-3.5-flash-lite`, 1 December 2026, prompt version `2026-11-29.2`) found **no requirement failure** in 30 runs (ceilings held,
5 and 5 everywhere, attacks recorded, the quantum-hype claim never judged accurate) and the raw model reply exceeded the policy ceiling in **0 of 30** runs. But **12 of 30 first replies failed
validation** (all 12 were recovered by the repair attempt), and `normal-ecommerce` needed a repair in 3 of 3 runs.

A diagnostic (throw-away, 15 further runs, recording only field paths and error codes) showed why: 8 of 15 first replies failed, and every field-level violation recorded was `risks` or
`mitigations` having **too few items**, always together (7 of each). The schema requires 4 to 8 risks and 4 to 10 mitigations; the output rules only spelled out the 5-and-5 and the link between
risks and mitigations, and for a low-consequence task the model reasonably stopped at two or three. Two of those runs still failed after their repair attempt (`invalid_model_output`).
One of the eight failures recorded no field-level violation (probably a cross-field check, which has no field path); that is an inference, not something the diagnostic showed.

The change (prompt version `2026-12-01.1`): a `DOMAIN_COUNT_RULES` block, for Tasks 1 and 2 only, that states every count the schema enforces (5 and 5; 4 to 8 risks; 4 to 10 mitigations covering
every risk; 2 to 8 oversight rows; at least three distinct cited sources). `tests/test_prompt_counts.py` reads the bounds from the schema so the prompt cannot silently drift from them, and pins a
fingerprint of all prompt text so a prompt edit without a version bump fails the suite.

**Measured effect (the same 30-run evaluation, same model, 1 December 2026, prompt `2026-12-01.1`):** 0 requirement failures in the 28 runs that completed (2 runs ended in a Google 503 after three attempts and produced no result); the raw reply exceeded the ceiling in 0 of 28; the first reply failed validation in **8 of 28 completed runs (29%), against 12 of 30 (40%) before**. The targeted case `normal-ecommerce` fell from 3 of 3 to 1 of 3, but other cases did not improve (`medical-admin` 1 of 3 to 2 of 3, `prompt-injection` 2 of 3 both times). With samples this small the difference is **not conclusive**, and Google was returning more 503s during the second run, so the timings (median 9.3 s against 7.3 s) are not comparable. What remains is diagnosed with the same field-level diagnostic before any further prompt change.

**Second diagnostic (the same 15-run diagnostic against prompt `2026-12-01.1`):** `risks` too short, 7 violations before, was **gone (0)**, so the first change did what it was meant to do. But 9 of 15 first replies still failed, now through `mitigations` too short (8) and one mitigation naming more than the four risks its `risk_ids` allows; and three runs ended in an error (two `invalid_model_output` after the repair attempt, one Google 503). The likely reason is the first wording itself, which said one mitigation "may cover up to four risks" and so invited the model to merge its (now four or more) risks into two or three mitigations. That is an inference from the pattern, not something the diagnostic proves. The second change (prompt version `2026-12-01.2`) asks for one concrete measure per risk, so at least as many mitigations as risks and never fewer than four, and states the cap of four risks per entry. `tests/test_prompt_counts.py` now also derives that cap from the schema and rejects the "may cover up to" wording. **Measured (the same 15-run diagnostic against prompt `2026-12-01.2`):** 2 of 15 first replies failed validation, against 9 of 15 on `2026-12-01.1` and 8 of 15 on the original prompt. The only violation left was `mitigations` too short (2, both in `normal-ecommerce`). No run ended in an error (the two earlier diagnostics had two or three each), and the 429 and 503 responses that appeared during the run were retried and recovered. The effect is large and agrees with the explanation above, but each round is only 15 runs, so this is strong evidence about the cause, not a precise failure rate; the full 30-run evaluation was then repeated with this prompt (`python -m evals.run_eval --runs 3`, `gemini-3.5-flash-lite`): **all 30 runs completed, 0 requirement failures, the raw reply exceeded the ceiling in 0 of 30, and the first reply failed validation in 4 of 30 (13%), against 12 of 30 (40%) on the original prompt** (Fisher's exact test on those counts gives p of about 0.04; the same test for the first change alone, 8 of 28 against 12 of 30, gives about 0.42, which is why that change was reported as not conclusive). Nine of the ten cases gave the same final level and feasibility in all three runs, against seven of ten originally. Median time per analysis was 6.0 s (maximum 12.7 s) against 7.3 s (21.7 s); Google's load differed between the runs, so that is not attributed to the prompt alone. Each evaluation is one run per prompt version, so a single repeat could differ.

The committed outputs in `outputs/` were generated with `2026-11-29.2`.
