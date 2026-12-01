# Task 3: Classical AI vs quantum computing at low, medium and high criticality

Generated 2026-12-01T08:57:13+00:00 · model `gemini-3.5-flash-lite` · prompt version `2026-11-29.2` · synthetic data only · AI-generated, human review required

> **How to read this report.** *Evidence layer* items are computed by application code or cite the verified source registry. *Model analysis* is Gemini's structured, validated explanation. *Recommendation* is opinion. Nothing here is medical, legal or financial advice.

## Task 3: Classical AI vs quantum computing

### Low-criticality tasks

Example tasks: Formatting and cleaning documents; Categorising non-sensitive content; Basic reminders and routine information retrieval

**1. core capability for this task type** _(quantum maturity: theoretical; evidence: no credible evidence)_
- Classical AI: Classical LLMs and conventional automation easily handle document formatting, content categorisation, and information retrieval with mature algorithms.
- Quantum computing: Quantum algorithms do not offer any native advantage for routine text formatting or basic document retrieval tasks.
- Feasibility today: Not feasible or necessary; classical tools are entirely sufficient for routine low-risk tasks.
- Cost and infrastructure: Requires standard server hardware for classical AI; quantum hardware involves prohibitive cryogenic infrastructure.
- Limitations: Quantum processors cannot natively process human language or execute standard business rules without massive classical overhead.
- Practical applications: None for routine document cleaning or categorisation.
- Future outlook _(possibility, not fact)_: Possibility: Quantum natural language processing remains speculative and is unlikely to replace classical NLP for basic text tasks.
- Sources: `[rivas-qml-survey-2026]`

**2. data loading and encoding overhead** _(quantum maturity: theoretical; evidence: theoretical only)_
- Classical AI: Classical systems ingest raw strings and structured data directly with linear complexity and negligible overhead.
- Quantum computing: Encoding classical text or categorical data into quantum states (QRAM or state preparation) often introduces severe computational bottlenecks that negate speedups.
- Feasibility today: Impractical due to state-preparation bottlenecks for unstructured text and categorical variables.
- Cost and infrastructure: High computational overhead for encoding circuits on noisy intermediate-scale quantum devices.
- Limitations: Data loading bottlenecks frequently outweigh any theoretical circuit execution speedups.
- Practical applications: None for standard administrative automation inputs.
- Future outlook _(possibility, not fact)_: Possibility: Advanced fault-tolerant memory architectures might eventually ease encoding, though classical ingestion will likely remain faster.
- Sources: `[aaronson-2015]`

**3. hardware maturity (NISQ, error correction)** _(quantum maturity: lab experimental; evidence: demonstrated in lab only)_
- Classical AI: Classical silicon hardware is highly reliable, highly scalable, and backed by decades of manufacturing refinement.
- Quantum computing: Current noisy intermediate-scale quantum hardware suffers from gate noise and decoherence, limiting circuits to short depths.
- Feasibility today: Feasible only for specialised physics simulations in controlled laboratory environments, not enterprise automation.
- Cost and infrastructure: Extremely expensive multi-million-dollar dilution refrigerators and specialized control electronics.
- Limitations: Qubit count and error rates restrict circuit depth; fault-tolerant logical qubits remain in early experimental phases.
- Practical applications: Specialised physics research benchmarks.
- Future outlook _(possibility, not fact)_: Possibility: Fault-tolerant architectures with thousands of error-corrected logical qubits may emerge over the coming decades.
- Sources: `[preskill-2018]` `[google-qec-2024]`

**4. evidence versus best classical baseline** _(quantum maturity: niche early access; evidence: classically matched or beaten)_
- Classical AI: Classical heuristics, Gurobi, and tensor network simulations solve complex problems rapidly and are constantly improving.
- Quantum computing: Recent quantum experiments claim advantages on specific physical benchmarks, but classical algorithms frequently match or simulate them efficiently.
- Feasibility today: Practical comparisons show classical baselines frequently outperform or match quantum demonstrations.
- Cost and infrastructure: Requires access to specialised quantum cloud services alongside high-performance classical supercomputers for benchmarking.
- Limitations: Demonstrated quantum advantages often rely on engineered datasets or specific physics observables rather than general tasks.
- Practical applications: Benchmark testing and algorithmic research.
- Future outlook _(possibility, not fact)_: Possibility: Rigorous comparative studies may eventually identify narrow problem classes where provable quantum advantages persist against optimized classical solvers.
- Sources: `[tang-2019]` `[begusic-chan-2024]` `[rivas-qml-survey-2026]`

**5. hybrid quantum-classical workflows** _(quantum maturity: niche early access; evidence: demonstrated in lab only)_
- Classical AI: Purely classical microservices and workflows execute reliably with predictable latencies and automated scaling.
- Quantum computing: Hybrid algorithms combine classical optimisation loops with quantum co-processors, but suffer from trainability hurdles like barren plateaus.
- Feasibility today: Feasible only for academic research and proof-of-concept optimisations.
- Cost and infrastructure: Complex hybrid cloud pipelines requiring tight synchronisation between classical schedulers and quantum QPUs.
- Limitations: Barren plateaus and trainability issues severely constrain the scalability of variational hybrid models.
- Practical applications: Experimental chemical simulation proofs-of-concept.
- Future outlook _(possibility, not fact)_: Possibility: Hybrid algorithms might serve as specialised co-processors for complex scientific workloads if trainability hurdles are overcome.
- Sources: `[cerezo-2025]` `[peruzzo-2014]`

**Useful today, classical:** Classical automation reliably formats documents, categorises text, and retrieves information with high speed and zero infrastructure overhead.

**Useful today, quantum:** Quantum computing provides no utility for routine document and categorisation tasks today, remaining strictly a laboratory research tool.

Claims to avoid:
- Quantum computers will soon replace classical LLMs for everyday office automation.
- Quantum speedups apply automatically to all data processing and categorisation tasks.
- Current NISQ processors offer commercial advantages for enterprise data workflows.

### Medium-criticality tasks

Example tasks: E-commerce support and product recommendation; Inventory, routing and scheduling optimisation; Order-status processing and transaction preparation

**1. Core capability for task type** _(quantum maturity: niche early access; evidence: classically matched or beaten)_
- Classical AI: Classical AI and operations research algorithms solve routing, scheduling, and recommendation tasks daily using mature heuristics and exact solvers.
- Quantum computing: Quantum algorithms exist for optimisation and simulation, but none provide a proven end-to-end commercial advantage for standard business tasks.
- Feasibility today: Feasible only as experimental hybrid runs or proof-of-concept tests for small problem instances.
- Cost and infrastructure: Requires specialized cryogenic dilution refrigerators, microwave electronics, and cloud access to rare QPUs.
- Limitations: Gate noise, limited qubit counts, and the absence of fault tolerance restrict problem size and accuracy.
- Practical applications: Toy-model physics simulations and early-stage algorithmic benchmarking.
- Future outlook _(possibility, not fact)_: Possibility that fault-tolerant devices could eventually speed up specific linear algebra or simulation subroutines.
- Sources: `[preskill-2018]` `[rivas-qml-survey-2026]`

**2. Data loading and encoding overhead** _(quantum maturity: theoretical; evidence: theoretical only)_
- Classical AI: Classical models ingest large datasets natively via standard memory pipelines with minimal pre-processing overhead.
- Quantum computing: Encoding classical data into quantum states can incur severe bottlenecks that erase theoretical algorithm speedups.
- Feasibility today: Not feasible for large-scale enterprise databases due to state preparation complexity.
- Cost and infrastructure: High computational overhead for classical pre-processing before circuit execution.
- Limitations: The quantum state preparation problem remains a major theoretical and practical bottleneck.
- Practical applications: None in commercial production; restricted to theoretical analysis.
- Future outlook _(possibility, not fact)_: Possibility of efficient RAM-like quantum memory interfaces if hardware advances significantly.
- Sources: `[aaronson-2015]` `[tang-2019]`

**3. Hardware maturity and error correction** _(quantum maturity: lab experimental; evidence: demonstrated in lab only)_
- Classical AI: Classical hardware consists of highly reliable silicon processors with robust error-correcting memory architectures.
- Quantum computing: Current quantum hardware operates in the Noisy Intermediate-Scale Quantum regime with physical qubits prone to decoherence.
- Feasibility today: Feasible for small physical demonstrations and basic error-correction milestone experiments.
- Cost and infrastructure: Extremely high capital expenditure, specialized facilities, and specialized maintenance teams required.
- Limitations: High error rates per gate limit circuit depth and prevent scaling to large business problems.
- Practical applications: Physical baseline benchmarking and surface-code memory demonstrations.
- Future outlook _(possibility, not fact)_: Possibility of million-qubit fault-tolerant systems in future decades.
- Sources: `[preskill-2018]` `[google-qec-2024]`

**4. Optimisation and hybrid workflows** _(quantum maturity: niche early access; evidence: classically matched or beaten)_
- Classical AI: Classical solvers like Gurobi and heuristic algorithms handle complex industrial routing and scheduling efficiently.
- Quantum computing: Hybrid quantum-classical algorithms attempt to offload specific subroutines to QPUs, but often match or lag classical baselines.
- Feasibility today: Feasible for small benchmark graphs and academic test problems.
- Cost and infrastructure: Requires tight integration between classical high-performance computing clusters and quantum backends.
- Limitations: Barren plateaus, trainability issues, and strong classical competitors limit practical utility.
- Practical applications: Experimental MaxCut and combinatorial optimization benchmarking.
- Future outlook _(possibility, not fact)_: Possibility that specialized hybrid heuristics could offer niche speedups for certain structured problems.
- Sources: `[blekos-qaoa-2024]` `[dupont-maxcut-2025]`

**5. Evidence versus classical baselines** _(quantum maturity: theoretical; evidence: classically matched or beaten)_
- Classical AI: Classical algorithms are heavily optimized, continuously benchmarked, and deployed at global scale.
- Quantum computing: Many claimed quantum advantages are matched or surpassed by improved classical algorithms or tensor network simulations.
- Feasibility today: Feasible only when comparing against deliberately weakened classical baselines.
- Cost and infrastructure: Requires ongoing auditing and classical simulation resources for verification.
- Limitations: Lack of universally accepted real-world datasets where quantum models prove superior without artificial constraints.
- Practical applications: Academic rigor testing, algorithm dequantization research, and verification studies.
- Future outlook _(possibility, not fact)_: Possibility of finding isolated problems where quantum models demonstrate certified asymptotic separation.
- Sources: `[tang-2019]` `[begusic-chan-2024]`

**Useful today, classical:** Classical AI and optimization tools handle enterprise tasks such as routing, scheduling, e-commerce support, and inventory management with high reliability and proven ROI.

**Useful today, quantum:** Quantum computers serve as experimental research platforms for physics simulations and algorithm testing, but offer no practical utility for standard commercial automation tasks today.

Claims to avoid:
- Claiming quantum computers can instantly solve enterprise routing and logistics problems
- Stating that quantum algorithms replace classical LLMs or traditional machine learning
- Confusing theoretical speedups with demonstrated commercial advantages

### High-criticality tasks

Example tasks: Medical record summarisation and clinical documentation support; Medical image analysis and drug or molecule simulation research; Clinician-facing decision support (never autonomous diagnosis or prescribing)

**1. Simulation and VQE (Variational Quantum Eigensolver)** _(quantum maturity: lab experimental; evidence: demonstrated in lab only)_
- Classical AI: Classical molecular dynamics, density functional theory, and deep learning surrogates solve many chemical simulation tasks efficiently on standard clusters.
- Quantum computing: NISQ and early fault-tolerant processors compute expectation values and ground-state energies for small model molecules.
- Feasibility today: Feasible only for small molecules and proof-of-principle physics models, far below the scale required for industrial drug discovery.
- Cost and infrastructure: Requires cryogenic dilution refrigerators, microwave control electronics, and specialized quantum programming expertise.
- Limitations: Barren plateaus, decoherence errors, and severe scaling overhead limit applicability to tiny molecular systems.
- Practical applications: Academic benchmark studies of simple molecules (such as HeH+) and exploratory quantum chemistry frameworks.
- Future outlook _(possibility, not fact)_: Possibility: fault-tolerant machines could eventually simulate complex molecular dynamics beyond classical reach.
- Sources: `[peruzzo-2014]` `[zhang-nmr-2025]`

**2. Data Loading and Encoding Overhead** _(quantum maturity: theoretical; evidence: theoretical only)_
- Classical AI: Classical models ingest large structured and unstructured datasets directly into GPU memory with straightforward pipelines.
- Quantum computing: Encoding classical data into quantum states requires deep circuits, creating severe state-preparation bottlenecks.
- Feasibility today: Impractical for high-dimensional clinical or medical datasets due to the exponential cost of amplitude encoding.
- Cost and infrastructure: High computational overhead for classical pre-processing computers feeding quantum state preparation routines.
- Limitations: Data loading bottlenecks frequently negate theoretical quantum algorithmic speedups when processing real-world data.
- Practical applications: Toy problems and specialized synthetic benchmark tasks designed to test small state encoders.
- Future outlook _(possibility, not fact)_: Possibility: advanced QRAM or efficient tensor loading protocols could alleviate encoding bottlenecks.
- Sources: `[aaronson-2015]` `[tang-2019]`

**3. Hardware Maturity (NISQ and Error Correction)** _(quantum maturity: lab experimental; evidence: demonstrated in lab only)_
- Classical AI: Mature, highly reliable classical semiconductor hardware scales efficiently across massive distributed cloud data centers.
- Quantum computing: Noisy intermediate-scale quantum devices possess limited qubit counts and high gate error rates.
- Feasibility today: Feasible only for isolated physics demonstrations and small logical memory experiments rather than production workloads.
- Cost and infrastructure: Exceedingly expensive specialized lab facilities with strict environmental and electromagnetic shielding requirements.
- Limitations: Physical noise limits circuit depth and execution fidelity, requiring massive overhead for error correction.
- Practical applications: Basic surface-code logical memory trials and benchmarking of physical qubit error suppression.
- Future outlook _(possibility, not fact)_: Possibility: fault-tolerant architectures with millions of physical qubits could enable stable long-running computations.
- Sources: `[preskill-2018]` `[google-qec-2024]`

**4. Quantum Machine Learning and QNNs** _(quantum maturity: lab experimental; evidence: classically matched or beaten)_
- Classical AI: Deep learning models achieve high accuracy on clinical decision support, medical imaging, and text summarization.
- Quantum computing: Quantum neural networks and quantum feature models show theoretical capacity advantages but mostly match classical performance.
- Feasibility today: Feasible only for small-scale simulations and low-dimensional engineered datasets.
- Cost and infrastructure: Requires hybrid classical-quantum infrastructure where classical processors orchestrate quantum parameter updates.
- Limitations: Contested speedup claims, trainability issues like barren plateaus, and lack of proven commercial advantage on real data.
- Practical applications: Academic research into hybrid quantum-classical classifiers and exploratory feature mapping.
- Future outlook _(possibility, not fact)_: Possibility: future fault-tolerant algorithms might offer tailored advantages for specific high-dimensional learning tasks.
- Sources: `[huang-2021]` `[rivas-qml-survey-2026]`

**5. Optimisation (QAOA and Hybrid Solvers)** _(quantum maturity: lab experimental; evidence: classically matched or beaten)_
- Classical AI: Classical solvers (e.g., Gurobi, heuristics) efficiently solve large-scale routing and combinatorial optimization tasks.
- Quantum computing: QAOA and hybrid quantum-classical semidefinite programming algorithms provide near-term approximation heuristics.
- Feasibility today: Feasible for small problem instances; larger scales rely on hardware simulations or projected performance.
- Cost and infrastructure: Hybrid cloud compute architecture combining classical optimization servers with quantum QPUs.
- Limitations: Current devices struggle with noise and scale, often performing comparably to or behind classical heuristics.
- Practical applications: Research into graph optimization, MaxCut benchmarks, and scheduling proof-of-concepts.
- Future outlook _(possibility, not fact)_: Possibility: optimized quantum hardware could eventually accelerate specific combinatorial search problems.
- Sources: `[blekos-qaoa-2024]` `[dupont-maxcut-2025]`

**Useful today, classical:** Classical AI models reliably power medical record summarisation, clinical decision support, and medical image analysis tasks.

**Useful today, quantum:** Quantum computers execute small-scale physics experiments, error-correction memory milestones, and academic algorithmic proofs.

Claims to avoid:
- Quantum computers can instantly solve any complex drug discovery or medical simulation problem.
- Today's quantum machines outperform classical LLMs and commercial automation software.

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

## Evidence limitations and assumptions

- All workflows are simulated; no real e-commerce, payment or medical system is connected.
- Medical content uses synthetic data only and is not medical advice. A qualified clinician must make clinical decisions.
- The model's text is generated and can contain errors; citations are restricted to a verified registry, but a citation shows that a source exists and is relevant, not that every sentence is a faithful summary of it.
- Risk scores are transparent heuristics for triage, not calibrated probabilities. Reviewers should challenge the factor values.
- Quantum findings distinguish theory, laboratory demonstrations and practical advantage; the field changes quickly and some sources are preprints (labelled).
- Regulatory summaries are not legal advice; application dates and scope change, so confirm against current official texts.
