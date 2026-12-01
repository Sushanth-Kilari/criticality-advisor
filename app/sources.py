"""Verified source registry (single source of truth for every citation).

Every entry was checked against the publisher, an official page or a scholarly index while
researching this project. The LLM may only cite ids that exist here; `validate_source_ids`
rejects anything else. Findings are paraphrased and each entry states its own limitations so
experimental results, theory, regulation and opinion are never blurred together.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict

SourceKind = Literal[
    "peer_reviewed_experiment",
    "peer_reviewed_review",
    "peer_reviewed_perspective",
    "peer_reviewed_theory",
    "preprint",
    "working_paper",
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
    """One entry of the verified source registry: what it is, its key finding, its limitations and the topics it supports."""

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
        authors="Tabassi (NIST)",
        venue="NIST",
        date="2023-01-26",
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
        title="Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile (NIST AI 600-1)",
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
        id="owasp-llm-2026",
        title="OWASP Top 10 for LLM Applications 2026",
        authors="OWASP GenAI Security Project",
        venue="OWASP GenAI Security Project (version 2026, status Published; exact release day deliberately not stated: official OWASP pages disagree by a day)",
        date="2026",
        url="https://genai.owasp.org/top-10-for-llm-applications-2026/",
        kind="standard_or_framework",
        key_finding="Lists ten risks: LLM01 Prompt Injection, LLM02 Sensitive Information Disclosure, LLM03 Excessive Agency, LLM04 Supply Chain, LLM05 Data and Model Poisoning, LLM06 Unbounded Consumption, LLM07 Misinformation, LLM08 Hidden Context Exposure, LLM09 Vector and Embedding Weaknesses, LLM10 Improper Output Handling. For prompt injection it says no reliable prevention exists today, so defence is architectural: least privilege, schema-validated output, deterministic policy checks at execution and human confirmation for privileged or irreversible actions. For excessive agency it recommends minimal tools and permissions, authorization enforced outside the LLM and user approval for high-impact actions.",
        limitations="A community consensus list, not an empirical study. The 2026 version and 'Published' status come from the README of the project's official GitHub repository (GenAI-Security-Project/GenAI-LLM-Top10, 2026/README.md, the canonical Markdown source), which also lists the ten identifiers; the genai.owasp.org category pages, read through a summarising fetch, state no date. The exact release day is deliberately NOT recorded: the repository README gave 4 August 2026 when read for this project, while a later third-party audit reported that OWASP's resource page displays 3 August 2026 (that page could not be reproduced here: the resource URL returned 404 when re-fetched), and no source was found that conclusively resolves the one-day difference. Categories were renumbered from the 2025 edition (for example Excessive Agency moved from LLM06 to LLM03 and Improper Output Handling from LLM05 to LLM10), so IDs from the two editions must not be mixed.",
        relevance="Threat mapping for this application (docs/ARCHITECTURE.md), including what it does not cover.",
        topics=("ecommerce", "medical", "security"),
    ),
    _s(
        id="greshake-2023",
        title="Not What You've Signed Up For: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection",
        authors="Greshake, Abdelnabi, Mishra, Endres, Holz and Fritz",
        venue="Proceedings of the 16th ACM Workshop on Artificial Intelligence and Security (AISec '23), pp. 79-90",
        date="2023-11-26",
        url="https://doi.org/10.1145/3605764.3623985",
        doi="10.1145/3605764.3623985",
        kind="peer_reviewed_experiment",
        key_finding="Introduces indirect prompt injection: instructions planted in content that an LLM-integrated application later retrieves can hijack it, demonstrated on real systems; retrieval blurs the line between data and instructions.",
        limitations="Bibliographic record confirmed through Crossref; the ACM page blocked automated access, so the finding is from the arXiv abstract. Demonstrations on specific 2023 products; success rates vary by model and defences.",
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
        venue="Quarterly Journal of Economics 140(2), 889-942 (published version)",
        date="2025-02-04",
        url="https://doi.org/10.1093/qje/qjae044",
        doi="10.1093/qje/qjae044",
        kind="peer_reviewed_experiment",
        key_finding="Published QJE version: in a study of 5,172 customer-support agents, access to a generative-AI assistant raised issues resolved per hour by 15% on average. Less experienced and lower-skilled workers improved both speed and quality (about 30% in the article's introduction), while the most experienced and highest-skilled workers saw small gains in speed and small declines in quality.",
        limitations="One firm and one software-support setting, with a human agent in the loop: not evidence for autonomous support. Bibliographic record confirmed through Crossref; the 5,172 and 15% figures were read from the publisher page through a summarising fetch, and the 30% comes from the introduction (not the abstract), so verify against the paper before quoting. Do not combine these figures with the working paper's (see brynjolfsson-nber-2023).",
        relevance="Evidence for productivity gains from AI-assisted (not autonomous) customer support.",
        topics=("ecommerce",),
    ),
    _s(
        id="brynjolfsson-nber-2023",
        title="Generative AI at Work (NBER Working Paper 31161)",
        authors="Brynjolfsson, Li and Raymond",
        venue="NBER Working Paper 31161 (issued April 2023, revised November 2023)",
        date="2023-04",
        url="https://www.nber.org/papers/w31161",
        doi="10.3386/w31161",
        kind="working_paper",
        key_finding="Working-paper version: 5,179 customer-support agents; productivity (issues resolved per hour) up 14% on average, including a 34% improvement for novice and low-skilled workers, with minimal impact on experienced and highly skilled workers.",
        limitations="A non-peer-reviewed earlier version whose numbers differ from the published article (5,172 agents, 15% average). Kept only to document the difference; cite the QJE version (brynjolfsson-2025). The page does not say which revision its abstract matches.",
        relevance="Shows how headline figures changed between the working paper and the published version.",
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
        title="Regulation (EU) 2024/1689 (AI Act): regulatory framework, Article 6 classification and application timeline",
        authors="European Union / European Commission",
        venue="Regulation (EU) 2024/1689; Commission AI Act page (last updated 27 November 2026); AI Act Service Desk (consolidated text)",
        date="2026-11-27",
        url="https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai",
        kind="law_or_regulation",
        key_finding="Dates (Commission page): in force 1 August 2024, applicable 2 August 2026 with exceptions; prohibited practices and AI literacy since 2 February 2025; general-purpose AI model obligations since 2 August 2025; high-risk systems in the Annex III areas from 2 December 2027; high-risk AI embedded in products regulated under Annex I from 2 August 2028. The AI Omnibus (proposed 19 November 2025, political agreement 7 May 2026) entered into force on 27 July 2026 and set the Annex III and Annex I dates. Classification (Article 6, consolidated text): under Article 6(1) an AI system is high-risk only where BOTH (a) it is a safety component of, or itself is, a product covered by the Annex I harmonisation legislation AND (b) that product must undergo third-party conformity assessment under that legislation. Article 6(1a) to 6(1c), added by the Omnibus, say systems used solely for non-safety aspects such as user assistance, efficiency, automation, convenience or quality control are not safety components unless their failure would endanger health and safety. Annex I Section A lists the Medical Devices Regulation (EU) 2017/745 and the In Vitro Diagnostic Regulation (EU) 2017/746. Under Article 6(2) the Annex III systems are also high-risk, but Article 6(3) lets an Annex III system escape that where it poses no significant risk of harm and meets a listed condition (a narrow procedural task, improving a completed human activity, detecting decision patterns without replacing human assessment, or a preparatory task), except that profiling of natural persons is always high-risk; Article 6(4) requires the provider to document that assessment. Article 14 requires high-risk systems to be designed so people can effectively oversee them and stay aware of automation bias. So not every medical AI application is high-risk.",
        limitations="Article 6, Annex I, Article 14 and the timeline were read on the AI Act Service Desk (the Commission's official site, showing the consolidated text with the Omnibus amendments marked) and the dates were re-checked on the Commission page. The EUR-Lex consolidated page returned an empty response, so the Official Journal text of the Omnibus was not opened, and Annex III's full list was not reproduced here. Whether a given medical AI is high-risk depends on its intended purpose, its device classification and whether third-party conformity assessment is required; administrative tools usually are not. General-purpose-AI obligations fall mainly on model providers, not on an application built on their model. Not legal advice.",
        relevance="Regulatory expectation of effective human oversight, and why medical AI is not classified automatically as high-risk.",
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
        relevance="Why this app accepts only built-in synthetic scenarios and generic task descriptions, screens common identifier patterns on a best-effort basis (not guaranteed de-identification) and redacts identifier-like strings before any model call.",
        topics=("medical",),
    ),
    _s(
        id="india-dpdp-2023",
        title="DPDP Rules, 2025 Notified (official PIB explainer on the Digital Personal Data Protection Act, 2023)",
        authors="Press Information Bureau, Government of India",
        venue="PIB explainer dated 17 November 2025 (Act enacted 11 August 2023)",
        date="2025-11-17",
        url="https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf",
        kind="regulatory_guidance",
        key_finding="The official PIB explainer says Parliament enacted the Act on 11 August 2023, that the Rules were notified on 14 November 2025, that together they give full effect to the Act, and that the Rules introduce an eighteen-month period for phased compliance. It does not list the per-rule schedule; that is in the two Gazette notifications (dpdp-act-gazette-2025 and dpdp-rules-gazette-2025).",
        limitations="An official explainer, not the legal text. It reports notification on 14 November 2025, whereas the Gazette notifications are printed and dated 13 November 2025 (their electronic registration codes carry 14112025); see the Gazette entries for the distinction. No DPDP-compliance claim is made for this application.",
        relevance="Official statement of when the Rules were notified and that compliance is phased over eighteen months.",
        topics=("medical", "ecommerce"),
    ),
    _s(
        id="dpdp-act-gazette-2025",
        title="Digital Personal Data Protection Act, 2023: notification appointing the dates of commencement (G.S.R. 843(E))",
        authors="Ministry of Electronics and Information Technology, Government of India",
        venue="The Gazette of India, Extraordinary, Part II, Section 3(i), No. 757, Thursday 13 November 2025 (electronic code CG-DL-E-14112025-267647)",
        date="2025-11-13",
        url="https://egazette.gov.in/WriteReadData/2025/267647.pdf",
        kind="law_or_regulation",
        key_finding="In exercise of section 1(2) of the Act, the Central Government appoints: (a) the date of publication of the notification in the Official Gazette for section 1(2), section 2, sections 18 to 26, sections 35 and 38 to 43, and sub-sections (1) and (3) of section 44; (b) one year from the date of publication for sub-section (9) of section 6 and clause (d) of sub-section (1) of section 27; and (c) eighteen months from the date of publication for sections 3 to 5, sub-sections (1) to (8) and (10) of section 6, sections 7 to 10, sections 11 to 17, section 27 except clause (d) of sub-section (1), sections 28 to 34, sections 36 and 37 and sub-section (2) of section 44.",
        limitations="Read in full from the Gazette PDF (English text; the Hindi text extracts with garbled font encoding). Both notifications count their periods from 'the date of publication of this gazette' without naming a calendar date. The Gazette issue is printed and dated 13 November 2025, but its electronic registration code carries 14112025 and the official PIB explainer reports notification on 14 November 2025, so the one-year and eighteen-month dates are 13 or 14 November 2026 and 13 or 14 May 2027 depending on which publication date applies. That one-day uncertainty is stated here, not resolved; whether the law fixes it is a legal question. On either reading, at 29 November 2026 the one-year provisions are in force and the eighteen-month provisions are not yet. Not legal advice, and no DPDP-compliance claim is made for this application.",
        relevance="The Act's own phased commencement: the primary source behind any statement about which DPDP provisions are in force.",
        topics=("medical", "ecommerce"),
    ),
    _s(
        id="dpdp-rules-gazette-2025",
        title="Digital Personal Data Protection Rules, 2025 (G.S.R. 846(E))",
        authors="Ministry of Electronics and Information Technology, Government of India",
        venue="The Gazette of India, Extraordinary, Part II, Section 3(i), No. 760, Thursday 13 November 2025 (electronic code CG-DL-E-14112025-267650)",
        date="2025-11-13",
        url="https://egazette.gov.in/WriteReadData/2025/267650.pdf",
        kind="law_or_regulation",
        key_finding="Made under section 40 of the Act after the draft published on 3 January 2025 (G.S.R. 02(E)). Rule 1(2): Rules 1, 2 and 17 to 21 come into force on the date of their publication in the Official Gazette. Rule 1(3): Rule 4 comes into force one year after the date of publication of this Gazette. Rule 1(4): Rules 3, 5 to 16, 22 and 23 come into force eighteen months after the date of publication of this Gazette.",
        limitations="Read from the Gazette PDF (English text; 41 pages, Hindi text garbled on extraction); the commencement rule was read verbatim, the remaining rules were not analysed here. Both notifications count their periods from 'the date of publication of this gazette' without naming a calendar date. The Gazette issue is printed and dated 13 November 2025, but its electronic registration code carries 14112025 and the official PIB explainer reports notification on 14 November 2025, so the one-year and eighteen-month dates are 13 or 14 November 2026 and 13 or 14 May 2027 depending on which publication date applies. That one-day uncertainty is stated here, not resolved; whether the law fixes it is a legal question. On either reading, at 29 November 2026 the one-year provisions are in force and the eighteen-month provisions are not yet. Not legal advice, and no DPDP-compliance claim is made for this application.",
        relevance="The Rules' own commencement schedule; why the consent-manager rule is in force while the main obligations are not yet.",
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
        id="google-echoes-nature-2025",
        title="Observation of constructive interference at the edge of quantum ergodicity",
        authors="Google Quantum AI and collaborators",
        venue="Nature 646(8086), 825-830",
        date="2025-10-22",
        url="https://www.nature.com/articles/s41586-025-09526-6",
        doi="10.1038/s41586-025-09526-6",
        kind="peer_reviewed_experiment",
        key_finding="Measures second-order out-of-time-order correlators (OTOC(2)) on a superconducting quantum processor and finds they stay sensitive to the underlying dynamics at long times; a phase-randomising protocol reveals constructive interference between Pauli strings, which the authors say gives OTOC(2) a high degree of classical simulation complexity. They add a Hamiltonian-learning example and conclude this indicates a viable path to practical quantum advantage.",
        limitations="Read from the abstract (via OpenAlex); the full text was behind a login. The experimental subject is a many-body physics observable, not a molecule and not a business task. 'A viable path to practical quantum advantage' is the authors' conclusion, not a demonstration of one. The abstract states no speed-up figure: the 13,000x number comes from Google's blog (google-echoes-blog-2025).",
        relevance="The peer-reviewed core of the 'Quantum Echoes' result and its narrow, non-commercial scope.",
        topics=("quantum",),
    ),
    _s(
        id="google-echoes-blog-2025",
        title="Our Quantum Echoes algorithm is a big step toward real-world applications for quantum computing",
        authors="Google (Neven and Smelyanskiy); companion Google Research post by Mi and Kechedzhi",
        venue="Google keyword blog (vendor announcement)",
        date="2025-10-22",
        url="https://blog.google/innovation-and-ai/technology/research/quantum-echoes-willow-verifiable-quantum-advantage/",
        kind="vendor_announcement",
        key_finding="Announces the Quantum Echoes (OTOC) algorithm on the Willow chip, claiming it runs 13,000 times faster than the best classical algorithm on a leading supercomputer and is 'verifiable' because another quantum computer of similar quality should reproduce the result. The companion Google Research post says the figure compares roughly 2 hours on Willow with a classical cost estimated at 13,000 times longer, after red-teaming with nine classical simulation algorithms. It also describes a separate NMR proof-of-principle on two molecules (15 and 28 atoms) with UC Berkeley and says that work is 'not yet beyond classical'.",
        limitations="A vendor announcement, not peer review. The 13,000x figure is Google's own estimate for a benchmark observable (second-order OTOC on up to about 65 qubits): not a measured classical run, and not a speed-up for molecular simulation or drug discovery. The two posts give slightly different qubit counts (105, 103 and 65). No independent classical-simulation challenge was found or read.",
        relevance="What the vendor claims, kept separate from the peer-reviewed paper and from the molecular work.",
        topics=("quantum",),
    ),
    _s(
        id="zhang-nmr-2025",
        title="Quantum computation of molecular geometry via many-body nuclear spin echoes",
        authors="Zhang et al. (Google Quantum AI and collaborators)",
        venue="arXiv:2510.19550 (preprint)",
        date="2025-10-22",
        url="https://arxiv.org/abs/2510.19550",
        kind="preprint",
        key_finding="Measures OTOCs by NMR on two organic molecules in a nematic liquid crystal (toluene and 3',5'-dimethylbiphenyl), uses them to augment molecular-dynamics models and estimate toluene's mean ortho-meta H-H distance and the mean dihedral angle of 3',5'-dimethylbiphenyl with accuracy and precision similar to independent spectroscopic measurements, and simulates the molecular OTOCs on the Willow processor with root-mean-square error 0.05 using zero-noise extrapolation.",
        limitations="A preprint (announced as to be submitted for peer review). The quantum processor simulates NMR data that was measured separately, and Google's own research post says this demonstration is not yet beyond classical, so it is a proof of principle: not a commercially useful structure-determination or drug-discovery result.",
        relevance="Shows what the molecular 'Quantum Echoes' demonstration actually is.",
        topics=("quantum", "medical"),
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
        id="dupont-maxcut-2025",
        title="Benchmarking quantum optimization for the maximum-cut problem on a superconducting quantum computer",
        authors="Dupont, Sundar, Evert, Bernal Neira, Peng, Jeffrey and Hodson",
        venue="Physical Review Applied 23, 014045 (arXiv:2404.17579)",
        date="2025-01-22",
        url="https://doi.org/10.1103/PhysRevApplied.23.014045",
        doi="10.1103/PhysRevApplied.23.014045",
        kind="peer_reviewed_experiment",
        key_finding="Runs a hybrid quantum-classical algorithm inspired by semidefinite-programming approaches on a superconducting quantum computer, using problem structure to handle 3-regular MaxCut instances of up to several thousand variables over thousands of random instances, with an average approximation ratio of 99%. Compared with Gurobi, simulated annealing and the Burer-Monteiro algorithm, the approach is reported as competitive against Gurobi but short of the other classical heuristics on a projected 100-qubit machine; the authors discuss routes to close the gap and the prospect of a practical speedup.",
        limitations="Read from the journal and arXiv abstracts only (full text is paywalled; the arXiv v2 abstract matches the published article). The large-scale comparison is a run-time projection for a hypothetical 100-qubit machine rather than a measured large-scale hardware run; one problem family and one hardware platform; a future speedup is stated as a prospect, not shown.",
        relevance="A concrete benchmark of a hybrid quantum optimisation method against strong classical solvers.",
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
        title="A comprehensive review of quantum machine learning: from NISQ to fault tolerance",
        authors="Wang and Liu",
        venue="Reports on Progress in Physics 87(11), 116402",
        date="2024-10-15",
        url="https://doi.org/10.1088/1361-6633/ad7f69",
        doi="10.1088/1361-6633/ad7f69",
        kind="peer_reviewed_review",
        key_finding="A review of quantum machine learning concepts for NISQ and fault-tolerant hardware, presented by the authors as comprehensive and unbiased; it reports no new data.",
        limitations="A review: breadth does not make individual algorithms practical, and it predates the 2026 experimental survey (rivas-qml-survey-2026). Read from the publisher's abstract page.",
        relevance="Broad overview of QML approaches and their hardware requirements.",
        topics=("quantum",),
    ),
    _s(
        id="rivas-qml-survey-2026",
        title="Quantum Machine Learning: An Experimental Survey",
        authors="Rivas, Resto, Rodriguez, Dajani and Alzahrani",
        venue="Quantum Reports 8(4), 123 (MDPI)",
        date="2026-11-12",
        url="https://doi.org/10.3390/quantum8040123",
        doi="10.3390/quantum8040123",
        kind="peer_reviewed_review",
        key_finding="A bounded critical survey of 107 experimental QML studies first released from 2024 to 6 August 2026 (searched in arXiv, IEEE Xplore and the ACM Digital Library, reported following PRISMA 2020), using a Quantum AI Stack framework, seven weighted appraisal criteria and a five-level maturity model. It finds that the best-corroborated evidence (quantum feature learning, quantum neural networks, hybrid quantum AI, quantum optimisation) mostly establishes parity with classical methods rather than advantage, that no capability is deployable, that surviving benefits are narrow and study-specific, and that null or negative findings occur at every level of evidence quality.",
        limitations="Read from the abstract only (the publisher page blocked automated access; the abstract came via OpenAlex). A bounded keyword-search survey of three databases dominated by recent studies of mixed quality; its maturity levels are described as provisional because inter-rater agreement was limited. Parity so far is not a proof that quantum advantage is impossible.",
        relevance="The most recent independent look at the QML evidence base; supports 'parity, not advantage, and not deployable'.",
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
        limitations=(
            "The supported JSON Schema subset varies by model and SDK version, so a schema one model accepts may be rejected by another. "
            "This project verified the schemas only up to the network boundary (the real LangChain client builds them); no live Gemini call was run."
        ),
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
if len(_BY_ID) != len(SOURCES):  # explicit raise: an assert would vanish under `python -O`
    raise RuntimeError("duplicate source id")


def get_source(source_id: str) -> Source:
    """The registry entry with this id (KeyError if there is none)."""
    return _BY_ID[source_id]


def all_source_ids() -> frozenset[str]:
    """Every id in the registry."""
    return frozenset(_BY_ID)


def unknown_source_ids(ids: Iterable[str]) -> list[str]:
    """The ids in `ids` that are not in the registry, sorted (empty when all are verified)."""
    return sorted({i for i in ids if i not in _BY_ID})


def resolve(ids: Iterable[str]) -> list[Source]:
    """Sources for the given ids, de-duplicated, in registry order."""
    wanted = set(ids)
    return [s for s in SOURCES if s.id in wanted]


def sources_for(*topics: Topic) -> list[Source]:
    """The registry entries that support any of the given topics."""
    return [s for s in SOURCES if any(t in s.topics for t in topics)]


def evidence_block(*topics: Topic) -> str:
    """Compact, trusted evidence list for the prompt (ids the model may cite)."""
    lines = []
    for s in sources_for(*topics):
        lines.append(f'<source id="{s.id}" kind="{s.kind}" cite="{s.short}">{s.key_finding} LIMITATION: {s.limitations}</source>')
    return "\n".join(lines)
