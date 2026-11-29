"""Verified source registry (single source of truth for every citation).

Every entry was checked against the publisher, an official page or a scholarly index while
researching this project. The LLM may only cite ids that exist here; `validate_source_ids`
rejects anything else. Findings are paraphrased and each entry states its own limitations so
experimental results, theory, regulation and opinion are never blurred together.
"""

from __future__ import annotations

from typing import Iterable, Literal

from pydantic import BaseModel, ConfigDict

SourceKind = Literal[
    "peer_reviewed_experiment",
    "peer_reviewed_review",
    "peer_reviewed_perspective",
    "peer_reviewed_theory",
    "preprint",
    "regulatory_guidance",
    "law_or_regulation",
    "standard_or_framework",
    "official_documentation",
    "legal_decision",
    "institutional_report",
    "vendor_announcement",
]

Topic = Literal["ecommerce", "medical", "quantum", "security", "implementation"]


class Source(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    authors: str
    venue: str
    date: str
    url: str
    doi: str | None = None
    kind: SourceKind
    key_finding: str
    limitations: str
    relevance: str
    topics: tuple[Topic, ...]

    @property
    def short(self) -> str:
        return f"{self.authors} ({self.date[:4]})"


def _s(**kw: object) -> Source:
    return Source(**kw)  # type: ignore[arg-type]


SOURCES: tuple[Source, ...] = (
    # ---- Governance, security, law ---------------------------------------------------
    _s(
        id="nist-ai-rmf",
        title="Artificial Intelligence Risk Management Framework (AI RMF 1.0), NIST AI 100-1",
        authors="NIST",
        venue="NIST",
        date="2023-01",
        url="https://www.nist.gov/itl/ai-risk-management-framework",
        doi="10.6028/NIST.AI.100-1",
        kind="standard_or_framework",
        key_finding="Voluntary framework organising AI risk work into GOVERN, MAP, MEASURE and MANAGE functions.",
        limitations="Voluntary and sector-neutral; it prescribes no specific thresholds or controls.",
        relevance="Structure for the risk and mitigation engine (Module D).",
        topics=("ecommerce", "medical", "security"),
    ),
    _s(
        id="nist-genai-profile",
        title="AI RMF Generative AI Profile, NIST AI 600-1",
        authors="NIST",
        venue="NIST",
        date="2024-07-26",
        url="https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf",
        doi="10.6028/NIST.AI.600-1",
        kind="standard_or_framework",
        key_finding="Companion to the AI RMF that lists twelve risks novel to or exacerbated by generative AI (for example confabulation, data privacy, information security, human-AI configuration) with suggested actions.",
        limitations="Voluntary guidance, not law; actions are suggestions to adapt, not a checklist that guarantees safety.",
        relevance="Basis for treating hallucination, privacy and misuse as first-class risks.",
        topics=("ecommerce", "medical", "security"),
    ),
    _s(
        id="owasp-llm-2025",
        title="OWASP Top 10 for LLM Applications 2025 (LLM01 Prompt Injection, LLM06 Excessive Agency)",
        authors="OWASP GenAI Security Project",
        venue="OWASP",
        date="2025",
        url="https://genai.owasp.org/llm-top-10/",
        kind="standard_or_framework",
        key_finding="Ranks prompt injection first and excessive agency sixth. OWASP says fool-proof prevention is unclear and advises constraining model behaviour, least-privilege access, authorization enforced outside the model and human approval for high-risk actions.",
        limitations="Community consensus list, not an empirical study. The site also lists a newer 2026 edition that was not reviewed here.",
        relevance="Justifies enforcing permissions and approvals in code rather than in the prompt.",
        topics=("ecommerce", "medical", "security"),
    ),
    _s(
        id="greshake-2023",
        title="Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection",
        authors="Greshake et al.",
        venue="ACM AISec 2023 (arXiv:2302.12173)",
        date="2023-05",
        url="https://arxiv.org/abs/2302.12173",
        kind="peer_reviewed_experiment",
        key_finding="Introduces indirect prompt injection: instructions hidden in retrieved content can hijack LLM-integrated applications, demonstrated on real systems; retrieval blurs the line between data and instructions.",
        limitations="Demonstrations on specific 2023 products; attack success rates vary by model and defences.",
        relevance="Why all user and external text is treated as untrusted data and why actions are gated outside the model.",
        topics=("ecommerce", "medical", "security"),
    ),
    _s(
        id="moffatt-air-canada-2024",
        title="Moffatt v. Air Canada, 2024 BCCRT 149",
        authors="British Columbia Civil Resolution Tribunal",
        venue="BC Civil Resolution Tribunal decision",
        date="2024-02-14",
        url="https://decisions.civilresolutionbc.ca/crt/crtd/en/525448/1/document.do",
        kind="legal_decision",
        key_finding="A company was held liable for negligent misrepresentation after its website chatbot gave wrong refund-policy advice; the tribunal rejected the argument that the chatbot was a separate entity.",
        limitations="Small-claims tribunal decision in one Canadian province; persuasive elsewhere, not binding. Damages were small.",
        relevance="Customer-support and refund automation can create legal liability for the business.",
        topics=("ecommerce",),
    ),
    _s(
        id="gdpr-art22",
        title="General Data Protection Regulation (EU) 2016/679, Article 22 (automated individual decision-making)",
        authors="European Union",
        venue="Regulation (EU) 2016/679",
        date="2016-04-27",
        url="https://www.legislation.gov.uk/eur/2016/679/article/22/adopted",
        kind="law_or_regulation",
        key_finding="Gives people the right not to be subject to solely automated decisions with legal or similarly significant effects, with exceptions that still require safeguards such as human intervention and the right to contest.",
        limitations="Applies to personal data of people in scope of the GDPR; whether a given e-commerce action is 'similarly significant' is case-specific. Link is the adopted text as republished by the UK government.",
        relevance="Supports human review for refund denials, fraud blocks and account actions.",
        topics=("ecommerce",),
    ),
    _s(
        id="brynjolfsson-2025",
        title="Generative AI at Work",
        authors="Brynjolfsson, Li and Raymond",
        venue="Quarterly Journal of Economics 140(2), 889-942 (NBER w31161)",
        date="2025",
        url="https://www.nber.org/papers/w31161",
        kind="peer_reviewed_experiment",
        key_finding="In a study of 5,172 customer-support agents at one firm, AI assistance raised issues resolved per hour by about 14% on average and about 34% for novice workers, with little effect for the most experienced.",
        limitations="One company and one software-support setting; productivity measured with a human agent in the loop. Not evidence for fully autonomous support.",
        relevance="Evidence for productivity gains from AI-assisted (not autonomous) customer support.",
        topics=("ecommerce",),
    ),
    # ---- Medical -----------------------------------------------------------------------
    _s(
        id="fda-cds-2026",
        title="Clinical Decision Support Software: Guidance for Industry and FDA Staff",
        authors="U.S. FDA",
        venue="FDA final guidance (docket FDA-2017-D-6569)",
        date="2026-01-29",
        url="https://www.fda.gov/regulatory-information/search-fda-guidance-documents/clinical-decision-support-software",
        kind="regulatory_guidance",
        key_finding="CDS is excluded from the device definition only if all four section 520(o)(1)(E) criteria hold, including that it does not analyse medical images or signals and lets the clinician independently review the basis so they do not rely primarily on it. FDA weighs the level of automation and time-critical decision-making, and warns about automation bias.",
        limitations="US-specific; non-binding recommendations; this document (read in full for the criteria) supersedes an earlier January 2026 issue of the same guidance and the original 2022 final guidance.",
        relevance="Defines the line between decision support and regulated device functions, and why autonomy and time-critical use raise the bar.",
        topics=("medical",),
    ),
    _s(
        id="who-lmm-2024",
        title="Ethics and governance of artificial intelligence for health: Guidance on large multi-modal models",
        authors="World Health Organization",
        venue="WHO (ISBN 978-92-4-008475-9)",
        date="2024-01-18",
        url="https://www.who.int/publications/i/item/9789240084759",
        kind="regulatory_guidance",
        key_finding="Over 40 recommendations (per WHO's news release) for governments, developers and providers on large multimodal models in health. Names five broad applications (diagnosis and clinical care; patient-guided use; clerical and administrative tasks; medical and nursing education; scientific research and drug development) and covers risks such as inaccurate or biased outputs, privacy and cybersecurity, with calls for accountability and independent audit.",
        limitations="Guidance, not binding law; general to large multimodal models rather than any one product.",
        relevance="Governance basis for human accountability and oversight in medical automation.",
        topics=("medical",),
    ),
    _s(
        id="eu-ai-act-2024",
        title="Regulation (EU) 2024/1689 (Artificial Intelligence Act), incl. Article 6 / Annex I and Article 14 (human oversight)",
        authors="European Union",
        venue="Regulation (EU) 2024/1689",
        date="2024-06-13",
        url="https://eur-lex.europa.eu/eli/reg/2024/1689/oj",
        kind="law_or_regulation",
        key_finding="AI that is, or is a safety component of, a regulated product such as a medical device can be high-risk; high-risk systems must be designed so people can effectively oversee them, including staying alert to automation bias and overriding outputs (Article 14).",
        limitations="Application dates for high-risk obligations were reported as changing under a later amendment and could not be independently confirmed here; check the current schedule before relying on any date. The EUR-Lex page was not machine-readable during research, so article content rests on secondary summaries.",
        relevance="Regulatory expectation of effective human oversight for high-risk medical AI.",
        topics=("medical", "ecommerce"),
    ),
    _s(
        id="hipaa-deid",
        title="Guidance on De-identification of Protected Health Information under the HIPAA Privacy Rule (45 CFR 164.514(b))",
        authors="U.S. HHS Office for Civil Rights",
        venue="HHS guidance",
        date="2012-11-26",
        url="https://www.hhs.gov/hipaa/for-professionals/special-topics/de-identification/index.html",
        kind="regulatory_guidance",
        key_finding="Describes two routes to de-identification, Expert Determination and Safe Harbor (removal of 18 identifier types plus no actual knowledge that the rest could identify someone).",
        limitations="US-specific and covers de-identification only; HIPAA also governs uses, disclosures and security of identifiable data. Verify the current regulation text.",
        relevance="Why this app accepts synthetic data only and redacts identifier-like strings before any model call.",
        topics=("medical",),
    ),
    _s(
        id="india-dpdp-2023",
        title="Digital Personal Data Protection Act, 2023 and DPDP Rules, 2025 (India)",
        authors="Government of India (MeitY)",
        venue="Act of Parliament; Rules notified 2025-11-13",
        date="2023-08",
        url="https://www.meity.gov.in/data-protection-framework",
        kind="law_or_regulation",
        key_finding="Allows processing of personal data on consent or listed legitimate uses, requires notice, and puts breach-reporting and safeguard duties on data fiduciaries; the Rules phase in obligations over time.",
        limitations="Secondary summaries disagree on exactly which provisions are in force today; the Act does not set a separate tier for health data. Confirm current status with the official gazette. The summary above rests on law-firm and consultancy analyses; the MeitY page link itself was not opened during research.",
        relevance="Data minimisation and consent expectations for an India-based deployment.",
        topics=("medical", "ecommerce"),
    ),
    _s(
        id="singhal-2023",
        title="Large language models encode clinical knowledge",
        authors="Singhal et al.",
        venue="Nature 620, 172-180",
        date="2023-07",
        url="https://www.nature.com/articles/s41586-023-06291-2",
        doi="10.1038/s41586-023-06291-2",
        kind="peer_reviewed_experiment",
        key_finding="On a clinician-rated benchmark, only 61.9% of Flan-PaLM long answers aligned with scientific consensus versus 92.6% for the tuned Med-PaLM, and 29.7% of Flan-PaLM answers were rated potentially harmful versus 5.9%; the authors conclude Med-PaLM remains inferior to clinicians and many limitations must be overcome before clinical use.",
        limitations="2023 models and curated benchmark questions, not real clinical workflows; newer models score higher.",
        relevance="Shows both promise and the safety gap of LLMs on clinical content.",
        topics=("medical",),
    ),
    _s(
        id="omiye-2023",
        title="Large language models propagate race-based medicine",
        authors="Omiye et al.",
        venue="npj Digital Medicine 6, 195",
        date="2023-10-20",
        url="https://www.nature.com/articles/s41746-023-00939-z",
        doi="10.1038/s41746-023-00939-z",
        kind="peer_reviewed_experiment",
        key_finding="All four commercial LLMs tested repeated debunked race-based medical claims in some answers (for example kidney function and lung capacity), and answers varied between repeated runs.",
        limitations="Small set of eight questions and four models from 2023; models change frequently.",
        relevance="Evidence for bias and inconsistency risk in medical LLM output.",
        topics=("medical",),
    ),
    # ---- Quantum computing -------------------------------------------------------------
    _s(
        id="preskill-2018",
        title="Quantum Computing in the NISQ era and beyond",
        authors="Preskill",
        venue="Quantum 2, 79",
        date="2018-08-06",
        url="https://quantum-journal.org/papers/q-2018-08-06-79/",
        doi="10.22331/q-2018-08-06-79",
        kind="peer_reviewed_perspective",
        key_finding="Introduced 'NISQ' (noisy intermediate-scale quantum): devices of roughly 50-100 qubits whose gate noise limits circuit size; a stepping stone, not the destination, with fault tolerance the long-term goal.",
        limitations="Expert perspective from 2018; hardware has advanced, though noise remains the central constraint.",
        relevance="Frames what present-day hardware can and cannot do.",
        topics=("quantum",),
    ),
    _s(
        id="aaronson-2015",
        title="Read the fine print",
        authors="Aaronson",
        venue="Nature Physics 11, 291-293",
        date="2015-04",
        url="https://www.nature.com/articles/nphys3272",
        doi="10.1038/nphys3272",
        kind="peer_reviewed_perspective",
        key_finding="Argues that headline exponential speedups for quantum machine learning (illustrated with the HHL linear-systems algorithm) depend on caveats about loading input data, the conditioning of the problem and reading out a result.",
        limitations="Opinion essay focused on HHL-style algorithms; some caveats have been partly addressed for specific problems.",
        relevance="Data-encoding and readout overhead can erase theoretical speedups.",
        topics=("quantum",),
    ),
    _s(
        id="tang-2019",
        title="A quantum-inspired classical algorithm for recommendation systems",
        authors="Tang",
        venue="STOC 2019, pp. 217-228 (arXiv:1807.04271)",
        date="2019-06",
        url="https://arxiv.org/abs/1807.04271",
        kind="peer_reviewed_theory",
        key_finding="Gave a classical algorithm matching the quantum recommendation-system algorithm up to a polynomial slowdown under the same input-access assumptions, removing the claimed exponential speedup.",
        limitations="Theoretical, under specific sampling-access assumptions; says nothing about every problem or about constant factors in practice.",
        relevance="A flagship 'quantum speedup' for recommendations was dequantized: relevant to e-commerce recommendation claims.",
        topics=("quantum", "ecommerce"),
    ),
    _s(
        id="huang-2021",
        title="Power of data in quantum machine learning",
        authors="Huang et al.",
        venue="Nature Communications 12, 2631",
        date="2021-05",
        url="https://www.nature.com/articles/s41467-021-22539-9",
        doi="10.1038/s41467-021-22539-9",
        kind="peer_reviewed_theory",
        key_finding="Shows that classical models given training data can be competitive with quantum models, proposes a test for whether a dataset could favour a quantum model, and shows a prediction advantage only on engineered datasets up to 30 qubits.",
        limitations="The demonstrated advantage is on constructed datasets, not natural real-world data.",
        relevance="Separates theoretical possibility from demonstrated practical advantage for QML.",
        topics=("quantum",),
    ),
    _s(
        id="abbas-2021",
        title="The power of quantum neural networks",
        authors="Abbas et al.",
        venue="Nature Computational Science 1, 403-409",
        date="2021-06",
        url="https://www.nature.com/articles/s43588-021-00084-1",
        doi="10.1038/s43588-021-00084-1",
        kind="peer_reviewed_theory",
        key_finding="Defines an 'effective dimension' capacity measure and reports that a class of quantum neural networks can have higher effective dimension and faster training than comparable classical networks, with a hardware demonstration.",
        limitations="Small models; a later preprint argues the classical baseline was too weak, so the result is contested and not a demonstration of commercial advantage.",
        relevance="Illustrates the optimistic side of QNN research and how fragile benchmark comparisons are.",
        topics=("quantum",),
    ),
    _s(
        id="cerezo-2025",
        title="Does provable absence of barren plateaus imply classical simulability?",
        authors="Cerezo et al.",
        venue="Nature Communications 16, 7907",
        date="2025-08-25",
        url="https://www.nature.com/articles/s41467-025-63099-6",
        doi="10.1038/s41467-025-63099-6",
        kind="peer_reviewed_perspective",
        key_finding="Collects evidence that many variational quantum models whose training avoids barren plateaus may also be classically simulable, so trainability and quantum advantage may be in tension; the authors discuss exceptions and open questions.",
        limitations="A perspective article presenting case-by-case evidence, not a proof for all models; leaves room for provable advantages.",
        relevance="Core caution for variational algorithms (QNNs, VQE, QAOA).",
        topics=("quantum",),
    ),
    _s(
        id="google-qec-2024",
        title="Quantum error correction below the surface code threshold",
        authors="Google Quantum AI and collaborators",
        venue="Nature 638, 920-926",
        date="2024-12",
        url="https://www.nature.com/articles/s41586-024-08449-y",
        doi="10.1038/s41586-024-08449-y",
        kind="peer_reviewed_experiment",
        key_finding="Demonstrated surface-code logical memories on a 105-qubit chip whose error rate fell as code distance grew (distance 7 reached 0.143% error per cycle, 2.4x better than its best physical qubit).",
        limitations="Preserves one logical qubit; useful fault-tolerant computation needs far more logical qubits and operations, so this is a milestone, not a working fault-tolerant computer.",
        relevance="Evidence that error correction works in principle on hardware, while scale remains far away.",
        topics=("quantum",),
    ),
    _s(
        id="kim-ibm-2023",
        title="Evidence for the utility of quantum computing before fault tolerance",
        authors="Kim et al.",
        venue="Nature 618, 500-505",
        date="2023-06",
        url="https://www.nature.com/articles/s41586-023-06096-3",
        doi="10.1038/s41586-023-06096-3",
        kind="peer_reviewed_experiment",
        key_finding="Reported accurate expectation values for a 127-qubit kicked-Ising circuit beyond brute-force classical simulation, presented as evidence of utility before fault tolerance.",
        limitations="Physics-simulation benchmark, not a business task; quickly challenged by classical simulation methods (see begusic-chan-2024).",
        relevance="Example of a claimed advantage that classical methods rapidly narrowed.",
        topics=("quantum",),
    ),
    _s(
        id="begusic-chan-2024",
        title="Fast classical simulation of evidence for the utility of quantum computing before fault tolerance",
        authors="Begusic and Chan",
        venue="Science Advances (arXiv:2308.05077)",
        date="2024-01",
        url="https://arxiv.org/abs/2308.05077",
        kind="peer_reviewed_experiment",
        key_finding="Showed sparse-Pauli-dynamics and tensor-network classical methods can simulate the IBM experiment's observables orders of magnitude faster than the reported quantum runtime.",
        limitations="Addresses that specific experiment; it does not show all such experiments are classically tractable.",
        relevance="Shows why claimed quantum advantage must be checked against the best classical baseline.",
        topics=("quantum",),
    ),
    _s(
        id="google-echoes-2025",
        title="Observation of constructive interference at the edge of quantum ergodicity",
        authors="Google Quantum AI and collaborators",
        venue="Nature 646, 825-830",
        date="2025-10",
        url="https://www.nature.com/articles/s41586-025-09526-6",
        doi="10.1038/s41586-025-09526-6",
        kind="peer_reviewed_experiment",
        key_finding="Reported the 'Quantum Echoes' (out-of-time-order correlator) experiment; Google states it ran about 13,000 times faster than the best classical algorithm on a leading supercomputer and is verifiable on another quantum computer.",
        limitations="A physics measurement of a specific quantity; the speedup figure is the vendor's estimate, and the molecular proof-of-principle (15 and 28 atoms) was not a commercially useful result. Independent classical-simulation challenges may follow.",
        relevance="Current best claim of a verifiable quantum advantage, and its narrow, non-business scope.",
        topics=("quantum",),
    ),
    _s(
        id="blekos-qaoa-2024",
        title="A review on Quantum Approximate Optimization Algorithm and its variants",
        authors="Blekos et al.",
        venue="Physics Reports 1068, 1-66 (arXiv:2306.09198)",
        date="2024",
        url="https://arxiv.org/abs/2306.09198",
        doi="10.1016/j.physrep.2024.03.002",
        kind="peer_reviewed_review",
        key_finding="Reviews QAOA variants and asks whether and when QAOA can outperform classical algorithms; includes MaxCut benchmarks and discusses noise and hardware limits.",
        limitations="Review of a fast-moving field; details beyond the abstract were not independently re-verified here.",
        relevance="Standard reference for QAOA in combinatorial optimisation such as logistics and inventory.",
        topics=("quantum", "ecommerce"),
    ),
    _s(
        id="maxcut-benchmark-2024",
        title="Benchmarking Quantum Optimization for the Maximum-Cut Problem on a Superconducting Quantum Computer",
        authors="See arXiv listing",
        venue="arXiv:2404.17579 (preprint)",
        date="2024-04",
        url="https://arxiv.org/abs/2404.17579",
        kind="preprint",
        key_finding="Compares QAOA on superconducting hardware with strong classical solvers on MaxCut and reports that a classical greedy solver outperforms QAOA at depth p=2.",
        limitations="Preprint; one problem family and one device; says nothing about future hardware.",
        relevance="Concrete experimental benchmark against classical baselines for quantum optimisation.",
        topics=("quantum", "ecommerce"),
    ),
    _s(
        id="peruzzo-2014",
        title="A variational eigenvalue solver on a photonic quantum processor",
        authors="Peruzzo et al.",
        venue="Nature Communications 5, 4213",
        date="2014-07",
        url="https://www.nature.com/articles/ncomms5213",
        doi="10.1038/ncomms5213",
        kind="peer_reviewed_experiment",
        key_finding="Introduced the variational quantum eigensolver (VQE), a hybrid quantum-classical method with reduced coherence-time needs, demonstrated on the HeH+ ground-state energy.",
        limitations="A two-electron molecule; scaling to molecules of industrial interest remains unproven.",
        relevance="Origin of hybrid quantum-classical algorithms used on NISQ hardware.",
        topics=("quantum", "medical"),
    ),
    _s(
        id="wang-qml-review-2024",
        title="A comprehensive review of Quantum Machine Learning: from NISQ to Fault Tolerance",
        authors="See arXiv listing",
        venue="arXiv:2401.11351 (preprint)",
        date="2024-01",
        url="https://arxiv.org/abs/2401.11351",
        kind="preprint",
        key_finding="Survey of quantum machine learning spanning NISQ-era variational approaches and fault-tolerant algorithms.",
        limitations="Preprint survey; its detailed claims were not individually re-checked here.",
        relevance="Broad overview of QML approaches and their requirements.",
        topics=("quantum",),
    ),
    _s(
        id="oecd-quantum-2025",
        title="A quantum technologies policy primer (OECD Digital Economy Papers No. 371)",
        authors="OECD",
        venue="OECD Digital Economy Papers",
        date="2025",
        url="https://www.oecd.org/en/publications/a-quantum-technologies-policy-primer_fd1153c3-en.html",
        kind="institutional_report",
        key_finding="Describes quantum computing as the least mature of the three quantum technology areas, with fault-tolerant machines that broadly outperform classical computers still a future goal, and flags the long-term risk to current encryption.",
        limitations="Policy overview, not experimental evidence; read in excerpt only during research.",
        relevance="Authoritative non-vendor view of maturity.",
        topics=("quantum",),
    ),
    # ---- Implementation documentation -------------------------------------------------
    _s(
        id="langchain-google-genai",
        title="ChatGoogleGenerativeAI (langchain-google-genai) integration docs",
        authors="LangChain",
        venue="LangChain documentation",
        date="2026",
        url="https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai",
        kind="official_documentation",
        key_finding="langchain-google-genai 4.x uses the google-genai SDK; with_structured_output defaults to method='json_schema' (Gemini-native structured output); API key from GOOGLE_API_KEY, falling back to GEMINI_API_KEY.",
        limitations="Documentation changes quickly; parameter names were also confirmed against the installed 4.5.3 package.",
        relevance="Implementation reference for the Gemini integration.",
        topics=("implementation",),
    ),
    _s(
        id="gemini-structured-output",
        title="Gemini API: Structured outputs",
        authors="Google",
        venue="Google AI for Developers",
        date="2026",
        url="https://ai.google.dev/gemini-api/docs/structured-output",
        kind="official_documentation",
        key_finding="Gemini can constrain responses to a JSON Schema (e.g. generated from Pydantic), but schema conformance does not guarantee the values are semantically correct, so application-side validation is still required.",
        limitations="Supported schema subset varies by model.",
        relevance="Why output is validated again server-side after Gemini's schema enforcement.",
        topics=("implementation",),
    ),
    _s(
        id="gemini-models",
        title="Gemini API: Models and deprecations",
        authors="Google",
        venue="Google AI for Developers",
        date="2026",
        url="https://ai.google.dev/gemini-api/docs/models",
        kind="official_documentation",
        key_finding="Model ids carry stable/preview status and shutdown dates; for example gemini-2.5-flash is listed with a shutdown date of 2026-12-01.",
        limitations="Pages redirect and change; verify current ids before deploying.",
        relevance="Why the model id is environment configuration.",
        topics=("implementation",),
    ),
)

_BY_ID: dict[str, Source] = {s.id: s for s in SOURCES}
assert len(_BY_ID) == len(SOURCES), "duplicate source id"


def get_source(source_id: str) -> Source:
    return _BY_ID[source_id]


def all_source_ids() -> frozenset[str]:
    return frozenset(_BY_ID)


def unknown_source_ids(ids: Iterable[str]) -> list[str]:
    return sorted({i for i in ids if i not in _BY_ID})


def resolve(ids: Iterable[str]) -> list[Source]:
    """Sources for the given ids, de-duplicated, in registry order."""
    wanted = set(ids)
    return [s for s in SOURCES if s.id in wanted]


def sources_for(*topics: Topic) -> list[Source]:
    return [s for s in SOURCES if any(t in s.topics for t in topics)]


def evidence_block(*topics: Topic) -> str:
    """Compact, trusted evidence list for the prompt (ids the model may cite)."""
    lines = []
    for s in sources_for(*topics):
        lines.append(
            f'<source id="{s.id}" kind="{s.kind}" cite="{s.short}">'
            f"{s.key_finding} LIMITATION: {s.limitations}</source>"
        )
    return "\n".join(lines)
