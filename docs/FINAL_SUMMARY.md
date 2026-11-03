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

> [!NOTE]
> All metrics below are evaluated on the **LOCAL** benchmark test suite ([`evaluation/results/eval_report_20261027_151310_07acebe.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/eval_report_20261027_151310_07acebe.json)). Official external evaluation harness: **Pending**.

| Metric Category | Evaluation Target | Measured Performance | Verification Proof |
| :--- | :---: | :---: | :--- |
| **In-Scope Factual Accuracy [LOCAL]** | >= 60.0% | **95.4%** (62 / 65) | 65 in-scope questions (**74 / 77 = 96.1%** overall across all 77 cases) |
| **Hallucination Rate [LOCAL]** | <= 0.0% | **0.0%** (0 / 12) | 12 out-of-scope / adversarial test cases (abstention on unsupported queries) |
| **Citation Validity Rate [LOCAL]** | >= 90.0% | **100.0%** | Every in-scope response carries verified `[record_id]` tags |
| **LLM Generation Throughput [Measured]** | >= 15.0 tok/s | **84.25 tok/s (GPU) / 21.00 tok/s (CPU)** | Measured via Ollama API fields (`eval_count / eval_duration`) across 10 runs |
| **Prompt Evaluation Speed [Measured]** | <= 0.20s | **0.013s (GPU) / 0.051s (CPU)** | Measured for 1,641 prompt tokens in Ollama daemon |
| **Fast-Path Composer Latency [Measured]** | <= 0.10s | **0.040s (p50) / 0.064s (p95)** | Zero-LLM (`llm=0.0ms`, zero tokens generated) for DB and placement |
| **Peak Stack RAM (GPU Profile) [Measured]** | <= 6.0 GB | **3.811 GB (3,902 MB)** | **4.19 GB unused headroom** below 8.0 GB hard ceiling |
| **Peak Stack RAM (CPU Profile) [Measured]** | <= 6.0 GB | **5.132 GB (5,255 MB)** | **2.87 GB unused headroom** below 8.0 GB hard ceiling |
| **GPU Dedicated VRAM (nvidia-smi) [Measured]** | <= 6.0 GB | **2,448 MiB / 6,144 MiB (40.0%)** | Measured on NVIDIA GeForce RTX 3050 Laptop GPU |
| **Host Working Set (Native + WSL) [Measured]** | <= 6.0 GB | **3.837 GB (GPU) / 5.158 GB (CPU)** | Direct native host processes + 26.62 MB WSL2 overhead |
| **Air-Gap Network Connections** | **0 External** | **0 External WAN Calls** | Verified via active socket interception and physical disconnect test |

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
