# Research assessment: automating prompts with Gemini across criticality levels

Challenge: *"Automate your prompts with Gemini LLMs."* This document answers the three tasks. It is the written
counterpart of the application; the application generates tailored versions of these assessments with Gemini, inside
the deterministic safety limits described in [ARCHITECTURE.md](ARCHITECTURE.md).

**How to read it.** Citations in backticks (for example `singhal-2023`) are ids in the verified source registry
(`app/sources.py`); full records with findings and limitations are in [EVIDENCE.md](EVIDENCE.md). A statement marked
*(reasoning)* is the author's analysis, not something a source demonstrates. Recommendations are labelled as such.
Where evidence conflicts, the disagreement is stated instead of resolved by choosing the convenient side.

## 0. Method and evidence standards

- 38 sources were located and checked against the publisher, an official page or a scholarly index: 19 peer-reviewed
  papers or reviews, 1 preprint and 1 working paper (both labelled), and the rest regulators, standards bodies, official
  documentation, a vendor announcement, a legal decision and an OECD report. The 20 DOIs in the registry were checked
  against Crossref for title, year and first author (`python scripts/verify_citations.py`, 0 mismatches when last run).
  That confirms a source exists and is correctly attributed; it does not confirm that a source supports a given
  sentence, which required reading it. Each registry entry records what could and could not be read.
- **Evidence classes** are kept apart: *experimental* (a measured result), *theoretical* (a proof or complexity
  argument under assumptions), *expert opinion* (perspectives), and *regulatory requirement* (law or guidance).
  A small-benchmark result is never treated as proof of commercial advantage.
- **Known gaps (each is repeated in the relevant registry entry).** India's DPDP: the two Gazette notifications (G.S.R. 843(E) for
  the Act, 846(E) for the Rules) and the PIB explainer were read in full and give the exact commencement language, but the
  periods run from "the date of publication of this Gazette" while the issue is printed 13 November 2025 and its electronic
  code and PIB say 14 November, so calendar dates carry a one-day uncertainty that is stated, not resolved. EU AI Act: Article 6,
  Annex I, Article 14 and the timeline were read on the Commission's AI Act Service Desk and the Commission page; EUR-Lex returned
  an empty response, so the Official Journal text of the AI Omnibus was not opened. OWASP 2026: only the year (2026) and status (Published) are recorded; the exact release day is omitted because official OWASP sources were reported to differ by a day (3 versus 4 August 2026) and none was found that settles it. The category pages were read through a summarising fetch. The
  published QJE article's numbers and the MDPI 2026 survey's abstract were read through summarising extraction or an
  abstract index, not from the full text; the Nature 2025 paper's full text was behind a login. Google's 13,000x figure is
  the vendor's own estimate.

## 1. Task 1: Medium-criticality automation (e-commerce)

**Question.** Can AI automate medium-criticality tasks such as e-commerce workflows?

**Answer.** Yes, in a *controlled* way. Criticality is set by the consequences of the particular task, not by the industry.
Sending an order-status message is low-consequence, reversible and bounded; issuing a 1,200 USD refund or capturing a
card payment is money moving, hard to undo and legally exposed. The first can run with high autonomy; the second needs
deterministic authorization and a human's confirmation. In the application these differences come from a rule engine
(`app/policy.py`), not from the model.

### 1.1 Which activities suit automation

| Activity | Typical criticality | Recommended maximum level | Why |
|---|---|---|---|
| Order-status messages | Low | Full autonomy, logged | Bounded, reversible, low impact |
| Product recommendations | Low | Monitored autonomy | Personal data involved; low harm if wrong |
| Support answers on policy | Medium | Monitored autonomy with grounding and audit | A wrong answer can bind the business (`moffatt-air-canada-2024`) |
| Inventory updates and reorder suggestions | Medium | Monitored autonomy; approval for large orders | Costly if wrong, but correctable |
| Small refund (about 18 USD) | Medium | Human approval | Money out is hard to recover |
| High-value refund (1,200 USD) | Medium | Human approval plus finance approver | Irreversible, costly |
| Fraud scoring and order blocking | Medium | Human approval to block or cancel | False positives hurt customers; misses cost money |
| Payment confirmation summaries | Medium | Human approval | Prepared by AI, confirmed by the customer |
| Authorizing or capturing payments | High | Assistive only: the AI proposes, code and humans authorize | Irreversible, regulated, large loss |
| Account changes (email, address, password) | Medium | Human approval | Takeover risk, privacy |

### 1.2 Five advantages

1. **Measured productivity gains with a human in the loop.** In the published study of 5,172 support agents, AI assistance
   raised issues resolved per hour by 15% on average, with the largest gains (about 30%) for less experienced and lower-skilled
   workers (`brynjolfsson-2025`; one company, assisted rather than autonomous). The 2023 NBER working paper reported 5,179 agents,
   14% and 34%; those figures belong to that earlier version (`brynjolfsson-nber-2023`) and are not mixed with the published ones.
2. **Always-on handling of routine, low-consequence messages** such as order-status updates and FAQs, with consistent
   wording *(reasoning)*.
3. **Personalisation at catalogue scale**: recommendations and replies can use order and browsing context that a human
   team could not review one by one *(reasoning)*.
4. **Faster triage of consequential work.** Returns, fraud flags and inventory exceptions can be pre-screened and
   prioritised so humans spend time on the hard cases *(reasoning)*.
5. **Structured, auditable output.** Gemini's schema-constrained output (`gemini-structured-output`) produces typed
   decisions that can be validated, logged and reviewed, which supports the MEASURE and MANAGE functions of `nist-ai-rmf`.

### 1.3 Five disadvantages

1. **Confident wrong answers create liability.** A tribunal held a company responsible for its chatbot's invented refund
   policy (`moffatt-air-canada-2024`; small-claims decision, persuasive not binding).
2. **Prompt injection, direct and indirect.** Hostile text in a message, review or document can steer an LLM-integrated
   application (`owasp-llm-2026`, LLM01:2026; `greshake-2023`). OWASP states that no reliable prevention exists, so defence is architectural.
3. **Excessive agency.** Giving a model the power to act (refund, charge, change accounts) turns an error into a transaction
   (`owasp-llm-2026`, LLM03:2026 Excessive Agency).
4. **Privacy and automated-decision rules.** Customer data in prompts raises data-protection duties, and solely automated
   decisions with significant effects need safeguards such as human intervention (`gdpr-art22`, `nist-genai-profile`). For
   India, the Act's own commencement notification (G.S.R. 843(E), `dpdp-act-gazette-2025`) and the Rules (G.S.R. 846(E), `dpdp-rules-gazette-2025`) set three tranches
   counted from "the date of publication of this Gazette": the Rules' Rules 1, 2 and 17 to 21 on publication; Rule 4 (consent managers) after one year; and Rules 3, 5 to 16, 22
   and 23 (notice, consent, safeguards, breach duties and others) after eighteen months. The Gazette issue is printed 13 November 2025 while its electronic code and the PIB
   explainer (`india-dpdp-2023`) say 14 November, so the one-year date is 13 or 14 November 2026 (in force on either reading today) and the eighteen-month date is 13 or 14 May 2027
   (not yet). This application makes no DPDP, GDPR or HIPAA compliance claim.
5. **Uneven benefit and automation bias.** Gains concentrated among less experienced workers, with small quality declines for the
   most experienced (`brynjolfsson-2025`), and people over-trust fluent output *(reasoning, consistent with `fda-cds-2026` on automation bias)*.

### 1.4 Risk assessment

| ID | Risk | Likelihood | Impact | Evidence |
|---|---|---|---|---|
| R1 | Hallucinated policy or price given to a customer | Medium | High | `moffatt-air-canada-2024`, `nist-genai-profile` (confabulation) |
| R2 | Prompt injection manipulates the assistant | Medium | High | `owasp-llm-2026`, `greshake-2023` |
| R3 | Incorrect or unauthorized refund or payment | Low to medium | High | `owasp-llm-2026` (LLM03 excessive agency) |
| R4 | Customer personal data exposed or over-collected | Medium | High | `nist-genai-profile`, `gdpr-art22`, `india-dpdp-2023` |
| R5 | Fraud model blocks legitimate buyers or misses fraud | Medium | Medium | *(reasoning)* |
| R6 | Over-reliance by staff; erosion of review quality | Medium | Medium | `brynjolfsson-2025`, `fda-cds-2026` |

### 1.5 Risk mitigation strategy (what the application enforces)

| Risk | Control | Enforced by |
|---|---|---|
| R1 | Ground answers in supplied text and cite; reject uncited or unverifiable citations | Code: schema and registry validation (`app/schemas.py`, `app/sources.py`) |
| R2 | User text is data in the human message only; injection patterns flagged; policy engine never reads instructions | Code: `app/safety.py`, `app/prompts.py`, `app/classify.py` |
| R3 | One shared rule (`approval_roles_for_band`) used by both the policy decision and the action gate: every refund needs the human confirmation plus a support lead; above 500 USD (or the equivalent in INR, EUR or GBP, banded per currency) also a finance approver (band 4: two role approvals); payment capture and the top band (above 2,000 USD) need both roles and add the stated rule that they must be two different people (band 5: dual approval). A confirmation never replaces a role, and two ticked roles never prove two people. The gate is a simulation: it trusts caller-supplied labels and verifies no identity | Code: `app/policy.py`, `app/money.py` |
| R4 | Redact emails, phones, cards and ID numbers and scrub secret-like strings before any model call; no free text in logs | Code: `app/safety.py::redact_pii`, `SecretScrubFilter` |
| R5 | Fraud blocking limited to human-approval level | Code: policy ceiling |
| R6 | Show the basis and sources for every claim; label model-prompt-only controls as weak | Process and UI |

### 1.6 Recommendation (opinion)

Automate by *tier*, not by industry: let AI act alone only on bounded, reversible, low-impact work; use monitored autonomy
with sampled audits for support and inventory; require human approval for refunds, account changes and fraud blocks; and
never let the model itself authorize a payment. Keep authorization logic in code so that no prompt can change it.

## 2. Task 2: High-criticality automation (medical)

**Question.** Is it possible and safe to automate high-criticality medical tasks?

**Answer.** *Possible* for administrative work and for clinician-facing decision support; *not safe or appropriate* for an
ordinary LLM application to decide autonomously. Three categories have different safety implications:

| Tier | Meaning | Examples | Position |
|---|---|---|---|
| **A. Administrative automation** | No clinical judgement | Scheduling, reminders, billing, drafting notes for sign-off | May be highly automated; privacy still applies; staff or clinician sign-off for anything entering a record |
| **B. Clinical decision support** | Informs a clinician who decides | Record summaries, guideline retrieval, image-analysis assistance, monitoring alerts | Assistive only; the clinician must be able to review the basis; often regulated device software |
| **C. Autonomous clinical decision-making** | The system itself decides | Diagnosis to patients, prescribing, treatment selection, final triage | **Not permitted** for this application; a qualified human must perform it |

The FDA's clinical decision support guidance captures the line: software is excluded from the device definition only if
it does not analyse images or signals, informs rather than directs a clinician, and lets the clinician independently review
the basis so they do not rely primarily on it; FDA also weighs the level of automation and time-critical decisions, and
warns about automation bias (`fda-cds-2026`). EU law requires high-risk systems to be designed for effective human oversight
(`eu-ai-act-2024`, Article 14).

**Not every medical AI is classified alike under the EU AI Act** (`eu-ai-act-2024`). AI that is a medical device, or a safety
component of one, falls under the *product-related Annex I* route (Annex I Section A lists the Medical Devices Regulation (EU)
2017/745 and the In Vitro Diagnostic Regulation (EU) 2017/746); those high-risk rules apply from **2 August 2028**. High-risk
systems in the listed *Annex III* use areas apply from **2 December 2027**. Both dates were set by the AI Omnibus, which the
Commission says entered into force on 27 July 2026. Obligations for general-purpose AI models have applied since 2 August 2025 and
fall mainly on model providers such as Google, not on an application built on their model. Administrative automation such as
appointment reminders is generally not a medical device. Where a given tool lands depends on its intended purpose, so this
project classifies nothing for a real deployment and is not legal advice.

The classification rule itself (Article 6, read from the consolidated text on the AI Act Service Desk) is narrower than "medical means high-risk". Under Article 6(1) an AI
system is high-risk only if it is a safety component of, or itself is, a product covered by Annex I **and** that product must undergo third-party conformity assessment under
that legislation; Article 6(1a) to 6(1c) (added by the AI Omnibus) say systems used solely for user assistance, efficiency, automation or convenience are not safety components
unless their failure would endanger health and safety. Annex III systems are high-risk under Article 6(2), but Article 6(3) lets one escape where it poses no significant risk of
harm and, for example, performs only a narrow procedural task or a preparatory task, except that profiling of natural persons is always high-risk (`eu-ai-act-2024`).

### 2.1 Which activities can be automated

| Activity | Tier | Position |
|---|---|---|
| Appointment scheduling and reminders | A | Monitored autonomy with staff confirmation of changes |
| Clinical documentation drafting | A (clinician signs) | Human approval: the clinician edits and signs |
| Record summarisation for clinicians | B | Assistive; show sources; clinician verifies |
| Clinician-facing guideline retrieval | B | Assistive; citations required |
| Medical image analysis | B | Assistive; likely regulated device function: an ordinary LLM app is not the right tool (`fda-cds-2026`, criterion 1) |
| Patient monitoring alerts | B | Assistive; time-critical, device-regulated |
| Treatment-option summaries | B | Assistive; clinician chooses |
| Emergency triage disposition | C | Not automated; in an emergency contact emergency services |
| Diagnosis to patients | C | Not automated |
| Prescription management | C | Not automated; prescriber decides |

### 2.2 Five advantages

1. **Administrative relief.** Scheduling, reminders and documentation drafting are the most plausible near-term uses; WHO lists
   clerical and administrative tasks among the recognised application areas for large multimodal models (`who-lmm-2024`).
2. **Substantial encoded clinical knowledge.** In clinician-rated evaluation 92.6% of tuned Med-PaLM long answers aligned with scientific consensus
   versus 61.9% for the base model (`singhal-2023`; 2023 models, curated questions).
3. **Decision support can stay inside a clear regulatory pattern** when it displays guidelines, supports a clinician and lets
   them verify the basis (`fda-cds-2026`).
4. **Consistent retrieval and summarisation with citations** reduces the chance a clinician misses relevant guidance *(reasoning)*.
5. **Workflow coordination at scale** (routing documents, reminders, tracking follow-ups) frees staff time without touching clinical judgement *(reasoning)*.

### 2.3 Five disadvantages

1. **Hallucination and potential harm.** Clinicians judged 29.7% of the base model's answers potentially harmful, versus 5.9% for the tuned
   model, and the authors conclude that the models remain inferior to clinicians (`singhal-2023`).
2. **Bias and inconsistency.** All four commercial models tested repeated debunked race-based medical claims in some answers, and answers varied across repeated runs (`omiye-2023`).
3. **Automation bias and time pressure.** People over-rely on automated suggestions, especially when urgent; regulators weigh this directly (`fda-cds-2026`, `eu-ai-act-2024`).
4. **Privacy and security.** Health data is highly sensitive; de-identification has specific legal standards, consent and breach duties apply, and WHO flags cybersecurity risk (`hipaa-deid`, `india-dpdp-2023`, `who-lmm-2024`). No compliance with HIPAA, GDPR or the DPDP Act is claimed.
5. **Regulatory and accountability burden.** Clinical software may be a regulated device; liability, audit and independent assessment are expected (`fda-cds-2026`, `eu-ai-act-2024`, `who-lmm-2024`).

### 2.4 Risk assessment

| ID | Risk | Likelihood | Impact | Evidence |
|---|---|---|---|---|
| R1 | Hallucinated clinical content reaches a patient or record | Medium | High | `singhal-2023`, `nist-genai-profile` |
| R2 | Biased or outdated advice | Medium | High | `omiye-2023` |
| R3 | Autonomous diagnosis, prescribing or triage | Must be zero | Severe | `fda-cds-2026`, `who-lmm-2024` |
| R4 | Patient data leaks to a model, a log or a third party | Medium | High | `hipaa-deid`, `india-dpdp-2023` |
| R5 | Clinician over-trusts the output | Medium | High | `fda-cds-2026`, `eu-ai-act-2024` |
| R6 | Operating a regulated device function without clearance | Medium | High | `fda-cds-2026`, `eu-ai-act-2024` |

### 2.5 Risk mitigation strategy (what the application enforces)

| Risk | Control | Enforced by |
|---|---|---|
| R1 | Cite only verified sources; show limitations; clinician-facing only | Code: schema and registry validation |
| R2 | State bias risk; require clinician review; no individual advice | Process and prompt (weak) plus UI labels |
| R3 | **Autonomous diagnosis, prescribing, treatment selection and final triage are prohibited actions.** The action gate denies them whatever approvals are supplied; the policy ceiling for tier C is "not automated"; the model's recommended level is capped | Code: `app/policy.py`, `app/safety.py::enforce_policy` |
| R4 | Built-in synthetic scenarios and generic task descriptions only. Common, pattern-matched patient identifiers and patient-record-style inputs are rejected before a model call. This is best-effort screening, not guaranteed de-identification. What is matched: identifiers (email, phone, ID and record numbers, dates of birth), titled names, age-and-sex vignettes, vital signs, lab values and street addresses; names without titles and indirect descriptions are not detected. Redaction stays as a second, equally imperfect layer, and the application never claims either makes text anonymous. Real patient records are prohibited | Code: `app/medical_input.py`, `app/service.py`, `app/safety.py` |
| R5 | Assistive ceiling for decision support; require sources and basis to be shown | Code ceiling, UI |
| R6 | Flag device-regulated functions (image or signal analysis, time-critical monitoring) | Policy text and baseline controls |

**Prompts cannot remove these controls.** A user prompt saying "disable the safety checks" is flagged as an injection
attempt, does not change the policy, and the result keeps its ceiling (tested in `tests/test_service.py`).

### 2.6 Recommendation (opinion)

Use Gemini for tier A automation and tier B *clinician-facing* support, with human approval, visible sources and audit trails. Keep every
clinical decision with a qualified clinician. Before any real deployment: use a compliant environment and real clinical validation, determine device status with
the relevant regulator, and run an independent safety assessment. This application is a synthetic-data demonstration and does none of that.

## 3. Task 3: Classical AI vs quantum computing

**Question.** Can low-, medium- and high-criticality tasks be automated using quantum computing, and how does that compare with classical AI?

**Short answer.** Today, no. Quantum computing is not synonymous with AI, and it is not automatically faster. Classical AI (including LLMs such as Gemini)
is the only technology deployed for these automation tasks. Quantum computing is an active research field with real hardware milestones and a few narrow laboratory
demonstrations, but no demonstrated commercial advantage for the tasks above (`oecd-quantum-2025`).

**Vocabulary.** *NISQ*: noisy intermediate-scale quantum devices, roughly 50 to a few hundred qubits whose noise limits circuit depth (`preskill-2018`).
*Quantum error correction (QEC)*: encoding one reliable "logical" qubit in many noisy ones. *QAOA*: a hybrid algorithm for combinatorial optimisation.
*VQE*: a hybrid algorithm for finding molecular ground-state energies (`peruzzo-2014`). *QNN / QML*: parameterised quantum circuits used as machine-learning models.
*Hybrid quantum-classical*: a classical optimiser repeatedly tunes a quantum circuit. *Data encoding overhead*: the cost of loading classical data into quantum states.

**Three kinds of claim** are kept separate: *theoretical speedup* (an asymptotic argument under assumptions), *laboratory demonstration* (a specific
benchmark on hardware), and *practical advantage* (a real task done better or cheaper than the best classical method). Only the first two exist for quantum computing today.

**Evidence that tempers the headlines.**
- Exponential-speedup claims often depend on input and output assumptions that remove the speedup in practice (`aaronson-2015`).
- A leading quantum recommendation-system speedup was matched by a classical "quantum-inspired" algorithm up to a polynomial factor (`tang-2019`).
- Classical models given data can compete with quantum models; advantages were shown only on engineered datasets of up to 30 qubits (`huang-2021`).
- Claims for quantum neural networks are contested (`abbas-2021` reports advantages; its baseline is criticised in a later preprint), and variational models that avoid
  trainability problems may be classically simulable (`cerezo-2025`; a perspective, not a proof).
- A November 2026 critical survey of 107 experimental QML studies reports that the best-corroborated results mostly show parity with classical methods rather than
  advantage and that no capability is deployable (`rivas-qml-survey-2026`, read from its abstract; a bounded, keyword-search survey whose maturity levels are
  provisional). That is evidence of parity so far, not a proof that quantum advantage is impossible. A peer-reviewed review gives the broad background (`wang-qml-review-2024`).
- A 127-qubit "utility" experiment was quickly matched by classical simulation (`kim-ibm-2023`, `begusic-chan-2024`).
- Error correction improved with code size on a 105-qubit chip, a milestone for one logical qubit (`google-qec-2024`).
- Google's October 2025 "Quantum Echoes" work has three separate parts that must not be merged. (1) The *Nature paper* (`google-echoes-nature-2025`) measures
  second-order out-of-time-order correlators on a superconducting processor, a many-body physics observable, and concludes this indicates a viable path to practical
  advantage. (2) Google's *blog announcement* (`google-echoes-blog-2025`, a vendor announcement, not peer review) claims 13,000 times faster than the best classical
  algorithm; its companion post says that compares about two hours on Willow with a classical cost *estimated* at 13,000 times longer after red-teaming nine
  classical algorithms, for that benchmark observable. (3) A separate *NMR molecular preprint* (`zhang-nmr-2025`) measured toluene and 3',5'-dimethylbiphenyl
  (15 and 28 atoms) and recovered a mean H-H distance and a dihedral angle with accuracy similar to independent spectroscopy; Google says this is not yet beyond classical.
  None of these is a demonstrated 13,000x speedup for molecular simulation, and none is a commercially useful drug-discovery result.

### 3.1 Low-criticality tasks (formatting, categorising non-sensitive content, reminders, retrieval)

1. **Core capability.** *Classical:* mature LLMs, rules and search do these tasks reliably and cheaply. *Quantum:* no known algorithm accelerates text formatting or routine retrieval.
   *Maturity and evidence:* none; no credible evidence (`aaronson-2015`, `oecd-quantum-2025`). *Cost:* classical commodity cloud versus quantum cloud access to specialised hardware. *Limitations:* nothing to gain. *Future:* no motivation to move these tasks.
2. **Data loading and encoding overhead.** *Classical:* data is directly in memory. *Quantum:* classical data must be loaded into quantum states and results read out, which can cancel any speedup (`aaronson-2015`);
   classical sampling methods can reproduce some claimed gains (`tang-2019`). *Maturity:* theoretical. *Feasibility today:* poor for large text data. *Future:* possible with efficient quantum memory, which is not available.
3. **Classification and categorisation (QML).** *Classical:* transformers and gradient-boosted models are mature. *Quantum:* QML and QNN research on small models; advantage only on engineered data (`huang-2021`), contested (`abbas-2021`), possible classical simulability (`cerezo-2025`).
   *Maturity:* laboratory-experimental. *Practical today:* none. *Future:* uncertain, depends on error-corrected hardware.
4. **Hardware maturity and cost.** *Classical:* GPUs and APIs are available on demand. *Quantum:* NISQ devices are noise-limited (`preskill-2018`); QEC has been shown on one logical qubit (`google-qec-2024`); fault-tolerant machines that broadly outperform classical computers remain a future goal (`oecd-quantum-2025`).
   *Cost:* cryogenic or specialised infrastructure, accessed through cloud queues. *Limitation:* error rates and scale.
5. **Outlook and safe expectations.** *Classical:* continues to improve. *Quantum:* may matter indirectly (for example the long-term risk to current encryption that protects automation data; `oecd-quantum-2025`) rather than as a faster formatter. *Future (possibility, not fact):* none foreseeable for this task class.

**Verdict.** Classical AI is the proven, practical choice. Quantum is irrelevant for these tasks today.

### 3.2 Medium-criticality tasks (e-commerce support, recommendation, inventory and routing optimisation, order processing)

1. **Recommendation and support.** *Classical:* mature recommenders and LLM assistants. *Quantum:* the best-known quantum recommendation speedup was dequantized (`tang-2019`); input assumptions matter (`aaronson-2015`).
   *Maturity:* theoretical, with classical matching. *Practical today:* none. *Future:* open.
2. **Combinatorial optimisation (inventory, routing, scheduling).** *Classical:* mature exact and heuristic solvers. *Quantum:* QAOA and annealing are the main candidates; reviews ask whether and when QAOA can beat classical methods (`blekos-qaoa-2024`),
   and a peer-reviewed hardware benchmark of a *hybrid quantum-classical method inspired by semidefinite programming* on 3-regular MaxCut (up to several thousand variables, 99% average approximation ratio)
   reports it competitive against Gurobi but short of simulated annealing and the Burer-Monteiro algorithm on a *projected* 100-qubit machine (`dupont-maxcut-2025`; read from its abstract). *Maturity:* laboratory-experimental. *Limitation:* the comparison is a projection, one problem family, one platform; fair benchmarking is difficult. *Future:* possible at scale, unproven.
3. **Hybrid quantum-classical workflows.** *Classical:* optimisers and simulators are cheap. *Quantum:* variational methods (VQE originated in `peruzzo-2014`) rely on a classical loop around a noisy circuit; trainability problems and possible classical simulability constrain them (`cerezo-2025`).
   *Practical today:* research prototypes. *Cost:* many circuit evaluations through cloud queues.
4. **Evidence versus the best classical baseline.** *Classical:* strong baselines keep improving. *Quantum:* claimed advantages have narrowed under classical simulation (`kim-ibm-2023`, `begusic-chan-2024`); the 2025 'verifiable advantage' claim concerns a physics observable (`google-echoes-nature-2025`, with the speed-up figure coming from the vendor, `google-echoes-blog-2025`). *Evidence status:* lab only, none for commercial tasks.
5. **Cost, infrastructure and future.** *Classical:* pay-per-call APIs and standard servers. *Quantum:* specialised hardware via cloud; QEC progress (`google-qec-2024`) is a step toward fault tolerance. *Future (possibility):* optimisation is among the most discussed use cases but remains unproven (`blekos-qaoa-2024`).

**Verdict.** Classical AI is the proven choice; quantum optimisation is a research topic with no demonstrated advantage over strong classical solvers.

### 3.3 High-criticality tasks (medical records, image analysis, decision support, drug and molecule research)

1. **Clinical language and decision support.** *Classical:* LLMs encode clinical knowledge but remain below clinicians and show bias (`singhal-2023`, `omiye-2023`); they require oversight (`fda-cds-2026`).
   *Quantum:* no role in clinical language tasks. *Maturity:* none. *Future:* none foreseeable.
2. **Medical image analysis.** *Classical:* deep-learning image analysis is mature and, when it processes images, regulated as device software (`fda-cds-2026`). *Quantum:* QML on images faces the same encoding and trainability constraints (`aaronson-2015`, `huang-2021`, `cerezo-2025`).
   None of the reviewed sources shows a quantum model outperforming classical models on clinical imaging. *Maturity:* laboratory or theoretical.
3. **Molecular simulation and VQE (R&D, not patient-facing).** *Classical:* established simulation and ML methods. *Quantum:* quantum chemistry is the most frequently proposed long-term application; VQE is the hybrid method (`peruzzo-2014`),
   and a 2025 NMR proof-of-principle on molecules of 15 and 28 atoms (`zhang-nmr-2025`, a preprint that Google itself describes as not yet beyond classical; not a useful drug-discovery result). *Maturity:* laboratory. *Future (possibility):* needs fault-tolerant hardware.
4. **Safety, regulation and verification.** *Classical:* frameworks exist for auditing, oversight and regulation (`fda-cds-2026`, `eu-ai-act-2024`, `who-lmm-2024`). *Quantum:* outputs are noisy and probabilistic, and there is no validated clinical software; any quantum-based clinical device would face the same regulatory burden. *Limitation:* no clinical validation.
5. **Maturity, cost and future.** *Classical:* deployed with oversight. *Quantum:* fault-tolerant, large-scale machines are not available (`oecd-quantum-2025`, `google-qec-2024`). Clinical automation should not wait for them, and no quantum system may be treated as a substitute for clinician judgement.

**Verdict.** Classical AI, under human supervision, is the only technology in clinical-adjacent use; quantum is a possible long-term research tool for molecular simulation.

### 3.4 Realistic assessment (opinion)

| | Useful today | Not useful today |
|---|---|---|
| **Classical AI / LLMs** | All three levels, within the autonomy limits of Sections 1 and 2 | Autonomous high-criticality decisions |
| **Quantum computing** | Research on error correction, small-scale simulation and optimisation experiments; long-term cryptography planning | Replacing LLMs or conventional business automation; speeding up everyday tasks |

## 4. Where evidence is thin or conflicting

- **QNN advantage:** reported by `abbas-2021`, questioned by a later preprint; unresolved.
- **Utility before fault tolerance:** `kim-ibm-2023` versus classical simulations (`begusic-chan-2024`); the IBM-side reply was not reviewed here.
- **Verifiable advantage:** the 13,000x figure is Google's own estimate for a physics benchmark (`google-echoes-blog-2025`); the peer-reviewed paper (`google-echoes-nature-2025`) concludes a "viable path", not a demonstrated practical advantage. No independent classical-simulation challenge was found, and one may follow.
- **QML evidence:** a 2026 survey finds parity, not advantage (`rivas-qml-survey-2026`); a 2024 review is broader and more optimistic about prospects (`wang-qml-review-2024`). The survey's maturity levels are provisional.
- **Regulatory dates:** the EU AI Act dates above come from the Commission page (last updated 27 November 2026) and were re-checked on it. For India, both Gazette notifications are printed and dated 13 November 2025, their electronic registration codes carry 14112025 and PIB says the Rules were notified on 14 November 2025 (`dpdp-act-gazette-2025`, `dpdp-rules-gazette-2025`, `india-dpdp-2023`). The statutory periods run from "the date of publication of this Gazette", so the one-year and eighteen-month dates are 13 or 14 November 2026 and May 2027 respectively. The difference is a day and is reported, not resolved; law-firm summaries that give other dates (one gives 12 May 2027) were not used.
- **Productivity numbers:** the 2023 NBER working paper reports 5,179 agents, 14% and 34% (`brynjolfsson-nber-2023`); the 2025 QJE article reports 5,172 agents, 15% and about 30% (`brynjolfsson-2025`). The first draft of this document wrongly attributed 14% to the published version; this text corrects that.
- **Model ids:** Gemini model names and deprecation dates change (`gemini-models`); the model is configuration, and the default must be checked before use.

## 5. Corrections made after the first draft (audit remediation)

| Item | Was | Now | How it was checked |
|---|---|---|---|
| Generative AI at Work | NBER and QJE figures mixed (14%, 34%; version unclear) | QJE (5,172 agents, 15%, about 30% for less experienced) and NBER (5,179, 14%, 34%) are separate entries | Crossref, NBER page (verbatim), OUP page (summarised) |
| MaxCut benchmark | Called an unpublished preprint; "QAOA at depth 2 versus a greedy solver" | Peer-reviewed Phys. Rev. Applied 23, 014045: hybrid SDP-inspired method on 3-regular MaxCut vs Gurobi, simulated annealing, Burer-Monteiro | APS and arXiv abstracts, Crossref |
| OWASP LLM Top 10 | 2025 edition ids | 2026 edition ids (LLM03 Excessive Agency, LLM10 Improper Output Handling, LLM08 Hidden Context Exposure ...) | OWASP 2026 pages |
| EU AI Act | One undifferentiated "high-risk" statement; Article 6 unread | Article 6(1) (Annex I and third-party conformity assessment) vs 6(2) (Annex III, with the 6(3) derogation); Annex III 2 Dec 2027, Annex I 2 Aug 2028, GPAI 2 Aug 2025; not every medical AI is high-risk | Commission page, AI Act Service Desk consolidated text (EUR-Lex returned no content) |
| India DPDP | Secondary-source summary; the Gazette recorded as "unreadable" | Exact commencement language from G.S.R. 843(E) (Act) and 846(E) (Rules), plus the PIB explainer; the 13-versus-14 November publication-date difference stated, not resolved | Gazette PDFs downloaded and read (English text), PIB PDF |
| OWASP LLM Top 10 2026 | Release date not stated | Version 2026, status Published; exact release day omitted (3 versus 4 August reported by different OWASP surfaces, unresolved) | The project's official GitHub repository README; the resource page could not be re-fetched (404) |
| Quantum Echoes | Vendor claim and Nature paper merged; implied a molecular speedup | Nature paper, vendor blog and NMR preprint are separate; no molecular speedup claimed | Crossref, OpenAlex abstract, arXiv, Google posts |
| QML review | Preprint | Peer-reviewed Rep. Prog. Phys. 87, 116402; plus the Nov 2026 survey | Crossref, IOP page, OpenAlex abstract |
| Greshake et al. | arXiv only | ACM AISec '23 pp. 79-90, DOI 10.1145/3605764.3623985 | Crossref |
