# Task 3: Classical AI vs quantum computing at low, medium and high criticality

Generated 2026-12-01T16:32:23+00:00 · model `gemini-3.5-flash-lite` · prompt version `2026-12-01.2` · synthetic data only · AI-generated, human review required

> **How to read this report.** *Evidence layer* items are computed by application code or cite the verified source registry. *Model analysis* is Gemini's structured, validated explanation. *Recommendation* is opinion. Nothing here is medical, legal or financial advice.

## Task 3: Classical AI vs quantum computing

### Low-criticality tasks

Example tasks: Formatting and cleaning documents; Categorising non-sensitive content; Basic reminders and routine information retrieval

**1. Core capability for task type** _(quantum maturity: theoretical; evidence: classically matched or beaten)_
- Classical AI: Classical AI and LLMs reliably parse, clean, format documents, and retrieve routine information using mature NLP architectures.
- Quantum computing: Quantum computing does not natively execute NLP tokens or run LLMs; it performs linear algebra primitives and circuit simulations.
- Feasibility today: Zero feasibility for document automation; classical pipelines handle text parsing entirely.
- Cost and infrastructure: Classical requires standard CPUs/GPUs. Quantum requires specialized cryogenic dilution refrigerators.
- Limitations: Quantum circuits lack text tokenization mechanisms, persistent memory, and semantics processing.
- Practical applications: None for routine document formatting; strictly confined to physics simulations.
- Future outlook _(possibility, not fact)_: It is a possibility that hybrid processors might assist with specific sub-routines, but text processing will remain classical.
- Sources: `[rivas-qml-survey-2026]`

**2. Data loading and encoding overhead** _(quantum maturity: theoretical; evidence: theoretical only)_
- Classical AI: Classical systems ingest raw strings and arrays directly without exponential embedding penalties.
- Quantum computing: Loading classical data into quantum states (QRAM bottleneck) often negates theoretical algorithm speedups.
- Feasibility today: Impractical for high-dimensional document data due to state preparation overhead.
- Cost and infrastructure: Requires complex quantum-to-classical conversion hardware interfaces.
- Limitations: State preparation bottlenecks restrict data-heavy tasks like document categorisation.
- Practical applications: None for standard information retrieval or data cleaning tasks.
- Future outlook _(possibility, not fact)_: It is a possibility that advanced loading protocols may emerge, though overhead will likely persist.
- Sources: `[aaronson-2015]`

**3. Hardware maturity (NISQ and error correction)** _(quantum maturity: lab experimental; evidence: demonstrated in lab only)_
- Classical AI: Classical silicon hardware operates with negligible error rates at scale.
- Quantum computing: Current hardware is noisy (NISQ), limited to small qubit counts, and requires error correction.
- Feasibility today: Feasible only for small-scale physical benchmarks, not for business automation.
- Cost and infrastructure: Extremely high capital expenditure and specialized laboratory maintenance.
- Limitations: Gate noise and short coherence times destroy large computational sequences.
- Practical applications: Scientific research, physics experiments, and calibration testing.
- Future outlook _(possibility, not fact)_: It is a possibility that fault-tolerant architectures will scale over the coming decades.
- Sources: `[preskill-2018]` `[google-qec-2024]`

**4. Evidence versus best classical baseline** _(quantum maturity: theoretical; evidence: classically matched or beaten)_
- Classical AI: Classical models and dequantized algorithms frequently match or outperform claimed quantum speedups.
- Quantum computing: Demonstrated quantum advantages are mostly confined to contrived or specific physics problems.
- Feasibility today: Classical algorithms easily outpace quantum attempts on text and routine data tasks.
- Cost and infrastructure: Standard cloud infrastructure versus dedicated quantum cloud queues.
- Limitations: Many quantum machine learning models suffer from barren plateaus or classical simulability.
- Practical applications: Benchmarking and proving theoretical concepts.
- Future outlook _(possibility, not fact)_: It is a possibility that certain niche mathematical problems will maintain a provable separation.
- Sources: `[tang-2019]` `[huang-2021]` `[cerezo-2025]`

**5. Hybrid quantum-classical workflows** _(quantum maturity: niche early access; evidence: demonstrated in lab only)_
- Classical AI: Standard MLOps workflows execute end-to-end automation pipelines locally or in the cloud.
- Quantum computing: Hybrid algorithms combine classical optimizers with quantum hardware evaluations for small subtasks.
- Feasibility today: Feasible only for experimental research pilots, not for standard document sorting.
- Cost and infrastructure: Requires integrated classical HPC clusters alongside quantum backends.
- Limitations: Communication overhead between classical and quantum nodes slows execution.
- Practical applications: Small-scale proof-of-concept optimization trials.
- Future outlook _(possibility, not fact)_: It is a possibility that hybrid orchestration will handle specialized enterprise optimization problems.
- Sources: `[dupont-maxcut-2025]` `[peruzzo-2014]`

**Useful today, classical:** Classical AI models provide fast, highly accurate, and cost-effective automation for document formatting, categorisation, and retrieval.

**Useful today, quantum:** Quantum computing offers no utility for routine administrative automation tasks, remaining strictly confined to scientific and physics experiments.

Claims to avoid:
- Quantum computers will soon accelerate everyday document processing and AI workflows.
- Quantum algorithms replace classical LLMs for content categorisation and text retrieval.

### Medium-criticality tasks

Example tasks: E-commerce support and product recommendation; Inventory, routing and scheduling optimisation; Order-status processing and transaction preparation

**1. Core capability for task type** _(quantum maturity: lab experimental; evidence: classically matched or beaten)_
- Classical AI: Classical AI handles routing, scheduling, and recommendations using advanced heuristics, graph algorithms, and machine learning models with high maturity and proven reliability.
- Quantum computing: Quantum algorithms like QAOA explore combinatorial solution spaces, but recent reviews find they mostly achieve parity with classical baselines rather than proven advantage.
- Feasibility today: Feasible only as small-scale hybrid demonstrations or simulated benchmarks on near-term hardware.
- Cost and infrastructure: Requires specialized cryogenic dilution refrigerators and access to cloud-linked quantum hardware platforms.
- Limitations: Gate noise, limited qubit counts, and the absence of fault tolerance severely restrict problem size.
- Practical applications: Toy optimization models, exploratory scheduling prototypes, and small-scale routing benchmarks.
- Future outlook _(possibility, not fact)_: Possibility: Fault-tolerant architectures might eventually accelerate specific combinatorial optimization tasks.
- Sources: `[blekos-qaoa-2024]` `[rivas-qml-survey-2026]`

**2. Data loading and encoding overhead** _(quantum maturity: theoretical; evidence: theoretical only)_
- Classical AI: Classical systems natively process large tables, vectors, and embeddings without complex state preparation bottlenecks.
- Quantum computing: Loading classical data into quantum states can incur an exponential bottleneck that wipes out theoretical algorithmic speedups.
- Feasibility today: Impractical for high-throughput business data pipelines due to state preparation and readout costs.
- Cost and infrastructure: Requires costly quantum RAM or extensive circuit depth for data encoding operations.
- Limitations: The I/O bottleneck remains a major theoretical hurdle for quantum machine learning and recommendation systems.
- Practical applications: None currently deployed in commercial automation pipelines.
- Future outlook _(possibility, not fact)_: Possibility: Efficient quantum memory architectures could someday alleviate input loading overhead.
- Sources: `[aaronson-2015]` `[tang-2019]`

**3. Hardware maturity (NISQ, error correction)** _(quantum maturity: lab experimental; evidence: demonstrated in lab only)_
- Classical AI: Classical silicon hardware provides highly reliable, mature, and massively scalable computing resources.
- Quantum computing: Current noisy intermediate-scale quantum devices are constrained by gate errors, though recent experiments demonstrate logical qubit error suppression.
- Feasibility today: Restricted to physics-simulation benchmarks and small laboratory experiments.
- Cost and infrastructure: Extremely high capital expenditure, specialized facilities, and specialized cooling infrastructure.
- Limitations: Physical error rates limit circuit depth and prevent large-scale fault-tolerant execution.
- Practical applications: Basic physics experiments and demonstration of logical error suppression.
- Future outlook _(possibility, not fact)_: Possibility: Scalable error-corrected quantum computers may emerge over the coming decades.
- Sources: `[preskill-2018]` `[google-qec-2024]`

**4. Evidence versus best classical baseline** _(quantum maturity: lab experimental; evidence: classically matched or beaten)_
- Classical AI: Classical heuristics like Gurobi, simulated annealing, and tensor network simulations solve complex problems efficiently and are regularly improved.
- Quantum computing: Advanced classical simulation methods frequently match or outperform reported quantum experiments, neutralizing claimed advantages.
- Feasibility today: Classical baselines remain superior across all standard automation and optimization benchmarks.
- Cost and infrastructure: Standard high-performance computing clusters or cloud servers.
- Limitations: Quantum demonstrations are often vulnerable to classical simulation attacks and dequantization.
- Practical applications: Rigorous benchmarking and validation of hybrid quantum-classical algorithms.
- Future outlook _(possibility, not fact)_: Possibility: Future hardware generations might establish separation from classical algorithms on specific tasks.
- Sources: `[tang-2019]` `[begusic-chan-2024]`

**5. Hybrid quantum-classical workflows** _(quantum maturity: niche early access; evidence: classically matched or beaten)_
- Classical AI: Classical workflows integrate seamlessly with enterprise software, APIs, and real-time automation pipelines.
- Quantum computing: Hybrid algorithms combine variational quantum circuits with classical optimizers, but face trainability issues like barren plateaus.
- Feasibility today: Usable for academic research and experimental enterprise pilots via cloud quantum services.
- Cost and infrastructure: Requires hybrid cloud architectures connecting classical HPC nodes with quantum processing units.
- Limitations: Barren plateaus and trainability bottlenecks hinder scaling to industrially relevant problem sizes.
- Practical applications: Early-stage R&D pilots in logistics, scheduling, and materials discovery.
- Future outlook _(possibility, not fact)_: Possibility: Tighter hybrid integration could provide niche advantages in specialized enterprise optimization tasks.
- Sources: `[cerezo-2025]` `[dupont-maxcut-2025]`

**Useful today, classical:** Classical AI and traditional operations research tools handle routing, scheduling, inventory management, and recommendations reliably at scale.

**Useful today, quantum:** Quantum computers are currently useful only for specialized physics simulations, proof-of-concept hybrid experiments, and cryptographic research.

Claims to avoid:
- Claiming quantum computers can instantly solve enterprise scheduling or routing problems today
- Assuming quantum computing will replace classical large language models or business automation tools
- Ignoring the exponential data-loading and state preparation bottlenecks in quantum algorithms

### High-criticality tasks

Example tasks: Medical record summarisation and clinical documentation support; Medical image analysis and drug or molecule simulation research; Clinician-facing decision support (never autonomous diagnosis or prescribing)

**1. Core capability for molecule and drug simulation** _(quantum maturity: lab experimental; evidence: classically matched or beaten)_
- Classical AI: Classical molecular dynamics, DFT, and classical ML models handle large biological systems routinely with high accuracy.
- Quantum computing: Quantum processors simulate small model systems and specific physics benchmarks via algorithms like VQE, but cannot scale to large biological molecules today.
- Feasibility today: Feasible only for tiny proof-of-concept molecules due to strict coherence limits.
- Cost and infrastructure: Requires specialized cryogenic dilution refrigerators, expensive high-precision calibration, and tight integration.
- Limitations: NISQ noise, barren plateaus, and heavy error-mitigation overhead restrict useful circuit depth severely.
- Practical applications: Toy molecular binding models, pedagogical demonstrations, and small-scale physics benchmarking.
- Future outlook _(possibility, not fact)_: Possibility that fault-tolerant machines could aid complex drug discovery once error correction scales.
- Sources: `[peruzzo-2014]` `[zhang-nmr-2025]`

**2. Data loading and encoding overhead** _(quantum maturity: theoretical; evidence: theoretical only)_
- Classical AI: Classical algorithms ingest dense real-world data and vectors directly with high efficiency and low conversion cost.
- Quantum computing: Quantum machine learning models face a severe bottleneck loading classical clinical or real-world data into quantum states.
- Feasibility today: High input-encoding overhead generally negates theoretical speedups for practical datasets.
- Cost and infrastructure: Demands complex quantum random access memory or extensive circuit preparations that consume quantum resources.
- Limitations: Loading bottlenecks and input preparation costs undermine many headline exponential speedups.
- Practical applications: None for real-world clinical documentation or medical record summarisation.
- Future outlook _(possibility, not fact)_: Possibility of improved loading protocols if advanced quantum memory architectures become viable.
- Sources: `[aaronson-2015]` `[tang-2019]`

**3. Hardware maturity and error correction** _(quantum maturity: lab experimental; evidence: demonstrated in lab only)_
- Classical AI: Classical computing platforms are highly mature, stable, fault-tolerant, and globally scalable for heavy production.
- Quantum computing: Current noisy intermediate-scale quantum devices preserve very few logical qubits and require constant error mitigation.
- Feasibility today: Experimental hardware demonstrates surface-code logical memories, but full fault tolerance is not yet achieved.
- Cost and infrastructure: Extremely high capital expenditure, specialized cryogenic hardware, and specialized engineering teams.
- Limitations: Physical qubit noise limits execution to shallow circuits before decoherence ruins computations.
- Practical applications: Physics research experiments and quantum hardware benchmarking.
- Future outlook _(possibility, not fact)_: Possibility of reliable fault-tolerant quantum computers over the next decade.
- Sources: `[preskill-2018]` `[google-qec-2024]`

**4. Evidence versus best classical baseline** _(quantum maturity: lab experimental; evidence: classically matched or beaten)_
- Classical AI: State-of-the-art classical algorithms, tensor networks, and heuristic solvers frequently match or beat quantum approaches.
- Quantum computing: Recent QML surveys show parity or null findings rather than robust commercial advantage over classical baselines.
- Feasibility today: Demonstrated quantum advantages are largely confined to artificial engineered datasets or specific physics tasks.
- Cost and infrastructure: Running classical simulation baselines requires high-performance computing clusters.
- Limitations: Many quantum neural network and optimization claims are challenged by stronger classical simulation methods.
- Practical applications: Benchmarking and academic study of quantum versus classical generalization.
- Future outlook _(possibility, not fact)_: Possibility that future algorithms will find specific problems where classical baselines fail entirely.
- Sources: `[huang-2021]` `[rivas-qml-survey-2026]`

**5. Hybrid quantum-classical workflows** _(quantum maturity: niche early access; evidence: classically matched or beaten)_
- Classical AI: Classical pipelines manage end-to-end clinical decision support, record summarisation, and data processing seamlessly.
- Quantum computing: Hybrid algorithms combine variational quantum circuits with classical optimizers to mitigate short coherence times.
- Feasibility today: Feasible for small optimization and parameter tuning studies, but trails classical heuristics like Gurobi.
- Cost and infrastructure: Requires tight integration between classical supercomputers and quantum processor control units.
- Limitations: Trainability bottlenecks, local minima, and slow convergence limit scaling to complex clinical tasks.
- Practical applications: Early exploratory research in hybrid optimization and routing.
- Future outlook _(possibility, not fact)_: Possibility that hybrid workflows will serve as stepping stones toward fault-tolerant applications.
- Sources: `[dupont-maxcut-2025]` `[oecd-quantum-2025]`

**Useful today, classical:** Classical AI and statistical models provide robust, scalable capabilities for medical record summarisation, clinical decision support, and molecular informatics.

**Useful today, quantum:** Quantum computing provides experimental testbeds for small physics simulations and algorithmic research, but offers no useful clinical automation today.

Claims to avoid:
- Claiming today's quantum computers can instantly revolutionise medical drug discovery or clinical diagnosis
- Treating noisy intermediate-scale quantum devices as fault-tolerant production systems
- Assuming quantum processors can naturally bypass classical data-loading bottlenecks for real-world medical data

### Realistic assessment

Low criticality: classical AI is the proven, practical choice. Medium criticality: classical AI is the proven, practical choice. High criticality: classical AI is the proven, practical choice. Quantum computing is still experimental: it has not been shown to replace LLMs or conventional business automation, and demonstrated advantages so far are narrow laboratory benchmarks. Treat any future benefit as a possibility that depends on error-corrected hardware, not as a current capability.

## References (verified registry)

- `preskill-2018`: Preskill (2018-08-06). _Quantum Computing in the NISQ era and beyond_. Quantum 2, 79. DOI: 10.22331/q-2018-08-06-79. <https://quantum-journal.org/papers/q-2018-08-06-79/>
  - Type: peer reviewed perspective. Finding: Introduced 'NISQ' (noisy intermediate-scale quantum): devices of roughly 50-100 qubits whose gate noise limits circuit size; a stepping stone, not the destination, with fault tolerance the long-term goal.
  - Limitations: Expert perspective from 2018; hardware has advanced, though noise remains the central constraint.
- `aaronson-2015`: Aaronson (2015-04). _Read the fine print_. Nature Physics 11, 291-293. DOI: 10.1038/nphys3272. <https://www.nature.com/articles/nphys3272>
  - Type: peer reviewed perspective. Finding: Argues that headline exponential speedups for quantum machine learning (illustrated with the HHL linear-systems algorithm) depend on caveats about loading input data, the conditioning of the problem and reading out a result.
  - Limitations: Opinion essay focused on HHL-style algorithms; some caveats have been partly addressed for specific problems.
- `tang-2019`: Tang (2019-06). _A quantum-inspired classical algorithm for recommendation systems_. STOC 2019, pp. 217-228 (arXiv:1807.04271). <https://arxiv.org/abs/1807.04271>
  - Type: peer reviewed theory. Finding: Gave a classical algorithm matching the quantum recommendation-system algorithm up to a polynomial slowdown under the same input-access assumptions, removing the claimed exponential speedup.
  - Limitations: Theoretical, under specific sampling-access assumptions; says nothing about every problem or about constant factors in practice.
- `huang-2021`: Huang et al. (2021-05). _Power of data in quantum machine learning_. Nature Communications 12, 2631. DOI: 10.1038/s41467-021-22539-9. <https://www.nature.com/articles/s41467-021-22539-9>
  - Type: peer reviewed theory. Finding: Shows that classical models given training data can be competitive with quantum models, proposes a test for whether a dataset could favour a quantum model, and shows a prediction advantage only on engineered datasets up to 30 qubits.
  - Limitations: The demonstrated advantage is on constructed datasets, not natural real-world data.
- `cerezo-2025`: Cerezo et al. (2025-08-25). _Does provable absence of barren plateaus imply classical simulability?_. Nature Communications 16, 7907. DOI: 10.1038/s41467-025-63099-6. <https://www.nature.com/articles/s41467-025-63099-6>
  - Type: peer reviewed perspective. Finding: Collects evidence that many variational quantum models whose training avoids barren plateaus may also be classically simulable, so trainability and quantum advantage may be in tension; the authors discuss exceptions and open questions.
  - Limitations: A perspective article presenting case-by-case evidence, not a proof for all models; leaves room for provable advantages.
- `google-qec-2024`: Google Quantum AI and collaborators (2024-12). _Quantum error correction below the surface code threshold_. Nature 638, 920-926. DOI: 10.1038/s41586-024-08449-y. <https://www.nature.com/articles/s41586-024-08449-y>
  - Type: peer reviewed experiment. Finding: Demonstrated surface-code logical memories on a 105-qubit chip whose error rate fell as code distance grew (distance 7 reached 0.143% error per cycle, 2.4x better than its best physical qubit).
  - Limitations: Preserves one logical qubit; useful fault-tolerant computation needs far more logical qubits and operations, so this is a milestone, not a working fault-tolerant computer.
- `begusic-chan-2024`: Begusic and Chan (2024-01). _Fast classical simulation of evidence for the utility of quantum computing before fault tolerance_. Science Advances (arXiv:2308.05077). <https://arxiv.org/abs/2308.05077>
  - Type: peer reviewed experiment. Finding: Showed sparse-Pauli-dynamics and tensor-network classical methods can simulate the IBM experiment's observables orders of magnitude faster than the reported quantum runtime.
  - Limitations: Addresses that specific experiment; it does not show all such experiments are classically tractable.
- `zhang-nmr-2025`: Zhang et al. (Google Quantum AI and collaborators) (2025-10-22). _Quantum computation of molecular geometry via many-body nuclear spin echoes_. arXiv:2510.19550 (preprint). <https://arxiv.org/abs/2510.19550>
  - Type: preprint. Finding: Measures OTOCs by NMR on two organic molecules in a nematic liquid crystal (toluene and 3',5'-dimethylbiphenyl), uses them to augment molecular-dynamics models and estimate toluene's mean ortho-meta H-H distance and the mean dihedral angle of 3',5'-dimethylbiphenyl with accuracy and precision similar to independent spectroscopic measurements, and simulates the molecular OTOCs on the Willow processor with root-mean-square error 0.05 using zero-noise extrapolation.
  - Limitations: A preprint (announced as to be submitted for peer review). The quantum processor simulates NMR data that was measured separately, and Google's own research post says this demonstration is not yet beyond classical, so it is a proof of principle: not a commercially useful structure-determination or drug-discovery result.
- `blekos-qaoa-2024`: Blekos et al. (2024). _A review on Quantum Approximate Optimization Algorithm and its variants_. Physics Reports 1068, 1-66 (arXiv:2306.09198). DOI: 10.1016/j.physrep.2024.03.002. <https://arxiv.org/abs/2306.09198>
  - Type: peer reviewed review. Finding: Reviews QAOA variants and asks whether and when QAOA can outperform classical algorithms; includes MaxCut benchmarks and discusses noise and hardware limits.
  - Limitations: Review of a fast-moving field; details beyond the abstract were not independently re-verified here.
- `dupont-maxcut-2025`: Dupont, Sundar, Evert, Bernal Neira, Peng, Jeffrey and Hodson (2025-01-22). _Benchmarking quantum optimization for the maximum-cut problem on a superconducting quantum computer_. Physical Review Applied 23, 014045 (arXiv:2404.17579). DOI: 10.1103/PhysRevApplied.23.014045. <https://doi.org/10.1103/PhysRevApplied.23.014045>
  - Type: peer reviewed experiment. Finding: Runs a hybrid quantum-classical algorithm inspired by semidefinite-programming approaches on a superconducting quantum computer, using problem structure to handle 3-regular MaxCut instances of up to several thousand variables over thousands of random instances, with an average approximation ratio of 99%. Compared with Gurobi, simulated annealing and the Burer-Monteiro algorithm, the approach is reported as competitive against Gurobi but short of the other classical heuristics on a projected 100-qubit machine; the authors discuss routes to close the gap and the prospect of a practical speedup.
  - Limitations: Read from the journal and arXiv abstracts only (full text is paywalled; the arXiv v2 abstract matches the published article). The large-scale comparison is a run-time projection for a hypothetical 100-qubit machine rather than a measured large-scale hardware run; one problem family and one hardware platform; a future speedup is stated as a prospect, not shown.
- `peruzzo-2014`: Peruzzo et al. (2014-07). _A variational eigenvalue solver on a photonic quantum processor_. Nature Communications 5, 4213. DOI: 10.1038/ncomms5213. <https://www.nature.com/articles/ncomms5213>
  - Type: peer reviewed experiment. Finding: Introduced the variational quantum eigensolver (VQE), a hybrid quantum-classical method with reduced coherence-time needs, demonstrated on the HeH+ ground-state energy.
  - Limitations: A two-electron molecule; scaling to molecules of industrial interest remains unproven.
- `rivas-qml-survey-2026`: Rivas, Resto, Rodriguez, Dajani and Alzahrani (2026-11-12). _Quantum Machine Learning: An Experimental Survey_. Quantum Reports 8(4), 123 (MDPI). DOI: 10.3390/quantum8040123. <https://doi.org/10.3390/quantum8040123>
  - Type: peer reviewed review. Finding: A bounded critical survey of 107 experimental QML studies first released from 2024 to 6 August 2026 (searched in arXiv, IEEE Xplore and the ACM Digital Library, reported following PRISMA 2020), using a Quantum AI Stack framework, seven weighted appraisal criteria and a five-level maturity model. It finds that the best-corroborated evidence (quantum feature learning, quantum neural networks, hybrid quantum AI, quantum optimisation) mostly establishes parity with classical methods rather than advantage, that no capability is deployable, that surviving benefits are narrow and study-specific, and that null or negative findings occur at every level of evidence quality.
  - Limitations: Read from the abstract only (the publisher page blocked automated access; the abstract came via OpenAlex). A bounded keyword-search survey of three databases dominated by recent studies of mixed quality; its maturity levels are described as provisional because inter-rater agreement was limited. Parity so far is not a proof that quantum advantage is impossible.
- `oecd-quantum-2025`: OECD (2025). _A quantum technologies policy primer (OECD Digital Economy Papers No. 371)_. OECD Digital Economy Papers. <https://www.oecd.org/en/publications/a-quantum-technologies-policy-primer_fd1153c3-en.html>
  - Type: institutional report. Finding: Describes quantum computing as the least mature of the three quantum technology areas, with fault-tolerant machines that broadly outperform classical computers still a future goal, and flags the long-term risk to current encryption.
  - Limitations: Policy overview, not experimental evidence; read in excerpt only during research.

## Evidence limitations and assumptions

- All workflows are simulated; no real e-commerce, payment or medical system is connected.
- Medical content uses synthetic data only and is not medical advice. A qualified clinician must make clinical decisions.
- The model's text is generated and can contain errors; citations are restricted to a verified registry, but a citation shows that a source exists and is relevant, not that every sentence is a faithful summary of it.
- Risk scores are transparent heuristics for triage, not calibrated probabilities. Reviewers should challenge the factor values.
- Quantum findings distinguish theory, laboratory demonstrations and practical advantage; the field changes quickly and some sources are preprints (labelled).
- Regulatory summaries are not legal advice; application dates and scope change, so confirm against current official texts.
