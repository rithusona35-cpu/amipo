# Executive Project Summary: Local Institutional QA System (PS7)

> **Team**: Team-11029  
> **Problem Statement**: Local Database Question-Answering System (PS7)  
> **Repository Release**: `v1.0.0` (Tagged `stage-3-final`)  
> **Core Guarantee**: **100% Offline Air-Gapped Operation | Zero Third-Party Cloud APIs | Under 8 GB RAM**

---

### 1. Executive Problem & Solution Overview
Universities and enterprises handle highly confidential student transcripts, examination evaluations, and attendance records. Querying this data via cloud LLMs violates student privacy regulations (FERPA/DPDP) and incurs recurring API costs. Our solution is a **production-ready, air-gapped Question-Answering system** running entirely on standard consumer hardware. It seamlessly joins unstructured PDF regulations with structured SQLite relational databases using fine-tuned Small Language Models (3B) and deterministic hybrid grounding—delivering answers checked against cited evidence with **0.0% measured hallucination rate** on benchmark test sets.

---

### 2. Guarded 5-Layer Architecture
1. **Deterministic Router**: Dispatches queries in $< 1\text{ ms}$ using regex patterns and semantic embedding fallbacks across Document, Database, Hybrid, and Unsupported modalities.
2. **Hybrid Document Retrieval**: Fuses dense `sentence-transformers/all-MiniLM-L6-v2` embeddings with lexical `BM25Okapi` (70/30 weight, similarity floor 0.30) over heading/table-aware chunks.
3. **Guarded Database Engine**: Queries 7 PII-sanitized canonical views (`v_*`) using parameterized SQL templates and an AST-validated NL-to-SQL fallback (`sqlglot`) executing in read-only mode (`PRAGMA query_only=ON`).
4. **Placement & Skill-Gap Engine**: Evaluates CDC placement eligibility criteria and computes student competency gaps against target job profiles, recommending catalog elective modules.
5. **Anti-Hallucination Grounding Validator**: Verifies that every assertion carries a validated `[record_id]` citation tag; triggers automated refusals on missing or partial evidence.

---

### 3. Key Measured Empirical Metrics

| Metric Category | Evaluation Target | Measured Performance | Verification Proof |
| :--- | :---: | :---: | :--- |
| **Hallucination Rate** | $\le 0.0\%$ | **0.0%** (0/30) | Strict evidence-grounded abstentions on unknown & adversarial benchmarks |
| **Citation Validity Rate** | $\ge 90.0\%$ | **100.0%** (114/114) | Every in-scope response carries verifiable `[record_id]` tags |
| **Retrieval Precision@3 (Dev)** | $\ge 0.250$ | **0.3056** | +17.8% relative gain over dense baseline |
| **Retrieval Recall@5 (Dev)** | $\ge 0.700$ | **0.8056** | +7.4% relative gain over dense baseline |
| **In-Scope Factual Accuracy** | $\ge 60.0\%$ | **68.6%** | Evaluated on 100-case local benchmark suite |
| **GPU Inference Latency (p50)** | $\le 5.0\text{ s}$ | **3.696 s** | Sub-4s deterministic local generation |
| **Peak Stack RAM (GPU Profile)** | $\le 6.0\text{ GB}$ | **1.453 GB (1,488 MB)** | **6.55 GB unused headroom** below 8 GB hard ceiling |
| **Peak Stack RAM (CPU Profile)** | $\le 6.0\text{ GB}$ | **2.895 GB (2,963 MB)** | **5.11 GB unused headroom** below 8 GB hard ceiling |
| **Host Working Set (Windows)** | $\le 8.0\text{ GB}$ | **2.625 GB (GPU) / 4.066 GB (CPU)** | Includes full WSL2 VM and Docker Desktop reservation |
| **Air-Gap Network Connections** | **0 Non-Local** | **0 Non-Localhost Calls** | Monitored via active Python socket audit hook |

---

### 4. Zero Cloud APIs & Full Air-Gap Compliance
- **Zero External Network Calls**: Environment strictly locked down via `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `HF_DATASETS_OFFLINE=1`, and `ANONYMIZED_TELEMETRY=False`.
- **Offline Model Provenance**: Embedding weights are baked locally into [`models/all-MiniLM-L6-v2`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/all-MiniLM-L6-v2); Ollama LLM (`qwen2.5:3b` / `institution-qa`) operates strictly on localhost `127.0.0.1:11434` with zero runtime downloading.
- **Audited Packaging**: Docker Compose isolates services on an internal bridge network (`internal: true`). Only UI port 8501 is published. Pre-vendored wheels enable `--no-index` builds. Native execution scripts ([`scripts/run_native.ps1`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/run_native.ps1) / [`scripts/run_native.sh`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/run_native.sh)) allow zero-virtualization execution.

---

### 5. Official Deliverables Index
- **Architecture Diagram**: [`docs/architecture_diagram.png`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture_diagram.png) & [`docs/architecture_diagram.pdf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture_diagram.pdf)
- **OpenAPI & Postman**: [`openapi.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/openapi.yaml) & [`docs/postman_collection.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/postman_collection.json)
- **Compliance & Licences**: [`docs/COMPLIANCE.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/COMPLIANCE.md)
- **RAM Benchmark**: [`docs/RAM_BENCHMARK.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/RAM_BENCHMARK.md)
- **Model Card**: [`docs/MODEL_CARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/MODEL_CARD.md)
- **Evaluation Report**: [`docs/EVALUATION_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/EVALUATION_REPORT.md)
- **5-Min Demo Script**: [`docs/DEMO_SCRIPT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DEMO_SCRIPT.md)
- **Presentation Deck**: [`docs/PRESENTATION_DECK.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/PRESENTATION_DECK.md)
- **Submission Checklist**: [`docs/SUBMISSION_CHECKLIST.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/SUBMISSION_CHECKLIST.md)
