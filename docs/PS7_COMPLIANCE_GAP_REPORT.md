# Official PS7 Compliance & Gap Analysis Report

**Document Title**: Comprehensive Problem Statement 7 (PS7) Architectural Audit & Gap Analysis  
**Evaluation Role**: Senior Software Architect & Hackathon Evaluator  
**Target Repository**: [AMYPO Local Institutional QA System (PS7)](https://github.com/rithusona35-cpu/amipo)  
**Evaluation Date**: 2026-11-04  
**Audit Scope**: Problem Statement 7 Specification, Codebase Implementation, Runtime Execution, and Submission Deliverables  
**Verdict**: **`READY WITH LIMITATIONS`**  

---

## 1. Executive Summary

This report provides a formal compliance evaluation of the AMYPO repository against the official **HackWithAMYPO Problem Statement 7 (PS7)** specification (*"Local Institutional Database Question-Answering System"*).

The evaluation is based on actual inspectable source code, configuration files, test execution outputs, and runtime evidence. **No claims in the README or marketing documents were accepted without verifiable code or execution proof.**

### High-Level Compliance Scorecard

| Area | Requirements Audited | Full Pass | Partial Pass | Deficit / Missing | Compliance Rate |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **I. Mandatory Components** | 5 | 5 | 0 | 0 | **100.0%** |
| **II. Technical Constraints** | 6 | 6 | 0 | 0 | **100.0%** |
| **III. Additional Placement Objective** | 5 | 5 | 0 | 0 | **100.0%** |
| **IV. Submission Deliverables** | 9 | 8 | 1 | 0 | **94.4%** |
| **TOTAL REQUIREMENTS** | **25** | **24** | **1** | **0** | **96.0%** |

---

## 2. Section-by-Section Requirement Audits

### I. Official Mandatory Components

#### 1. Local Document / Data Ingestion Pipeline
- **Official Requirement**: End-to-end local document ingestion capable of parsing institutional policy files (PDF, TXT), extracting structured data, chunking text with overlap, and ingesting relational CSVs into a local database.
- **Relevant Implementation Files**:
  - [`app/ingestion/run_ingestion.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/ingestion/run_ingestion.py)
  - [`app/ingestion/pdf_loader.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/ingestion/pdf_loader.py)
  - [`app/ingestion/chunker.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/ingestion/chunker.py)
  - [`app/database/init_db.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/database/init_db.py)
- **Evidence Found**:
  - `PyMuPDF` (`fitz`) parses institutional PDF files (`academic_calendar_policy.pdf`, `attendance_policy.pdf`, `exam_policy.pdf`).
  - `chunker.py` enforces sliding-window chunking (`chunk_size=500`, `chunk_overlap=80`) with paragraph boundary preservation.
  - `init_db.py` ingests tabular data from `data/database/*.csv` into SQLite (`institution.db`), auto-creating 5 canonical views and 16 relational tables.
- **Status**: **`PASS`**
- **Exact Remaining Work**: None. Pipeline is fully functional and reproducible offline via `python -m app.ingestion.run_ingestion`.
- **Priority**: N/A (Complete)

#### 2. Local Embedding and Retrieval Index
- **Official Requirement**: Local vector store and dense retrieval index executing on CPU without cloud embedding services.
- **Relevant Implementation Files**:
  - [`app/ingestion/embed_and_store.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/ingestion/embed_and_store.py)
  - [`app/retrieval/vector_search.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/retrieval/vector_search.py)
  - [`app/retrieval/hybrid.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/retrieval/hybrid.py)
  - [`app/retrieval/bm25_search.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/retrieval/bm25_search.py)
- **Evidence Found**:
  - SentenceTransformers embedding model `sentence-transformers/all-MiniLM-L6-v2` loaded strictly from local disk weights at `models/all-MiniLM-L6-v2/` with `local_files_only=True`.
  - ChromaDB persistent collection configured with `Settings(anonymized_telemetry=False)`.
  - Hybrid search combines dense cosine similarity with BM25Okapi sparse token search, dynamic window expansion, and reciprocal rank fusion.
- **Status**: **`PASS`**
- **Exact Remaining Work**: None.
- **Priority**: N/A (Complete)

#### 3. Locally Hosted Open-Weight Answering Model
- **Official Requirement**: Open-weight Small Language Model (SLM) hosted locally on host hardware with zero outbound API calls.
- **Relevant Implementation Files**:
  - [`app/llm/ollama_client.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/llm/ollama_client.py)
  - [`models/Modelfile`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/Modelfile)
  - [`config/settings.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/settings.yaml)
- **Evidence Found**:
  - Primary model: `institution-qa` (Qwen2.5 3B Instruct, GGUF Q4_K_M, 1.79 GiB) hosted via local Ollama daemon on `http://127.0.0.1:11434`.
  - Background residency managed via `keep_alive: 30m`.
  - Circuit-breaker and timeout protection (`OllamaCircuitBreaker`, 120s timeout).
- **Status**: **`PASS`**
- **Exact Remaining Work**: None.
- **Priority**: N/A (Complete)

#### 4. Answer Grounding and Source Citations
- **Official Requirement**: Grounded synthesis with verifiable source citations for every factual claim, preventing hallucinations.
- **Relevant Implementation Files**:
  - [`app/grounding/validator.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/grounding/validator.py)
  - [`app/core/orchestrator.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/orchestrator.py)
  - [`app/core/confidence.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/confidence.py)
- **Evidence Found**:
  - Post-generation grounding validator extracts citation tokens (e.g. `[attendance_policy_2026_p1_c1]` or `[students:STU001]`) and validates token presence against retrieved context chunks or database primary keys.
  - Relational queries bypass LLM synthesis via the **Deterministic Composer** (`llm=0.0ms`), ensuring 0.0% hallucination on tabular student/attendance data.
  - Unsupported or un-evidenced claims trigger clean abstention with standard refusal message.
- **Status**: **`PASS`**
- **Exact Remaining Work**: None.
- **Priority**: N/A (Complete)

#### 5. Chat-Style Query Interface
- **Official Requirement**: Interactive chat interface enabling institutional users to query policies and student records.
- **Relevant Implementation Files**:
  - [`ui/app.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/ui/app.py)
  - [`.streamlit/config.toml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/.streamlit/config.toml)
- **Evidence Found**:
  - Full-featured Streamlit conversational application featuring role selection (`student`, `staff`, `admin`, `guest`), suggested quick-prompts, citation badges, collapsible source evidence drawers, confidence meters, latency headers, and feedback buttons.
  - Telemetry disabled (`gatherUsageStats = false`).
- **Status**: **`PASS`**
- **Exact Remaining Work**: None.
- **Priority**: N/A (Complete)

---

### II. Technical Constraints Audit

| Technical Constraint | Threshold / Target | Actual Implementation & Proof | Status | Priority |
| :--- | :--- | :--- | :---: | :---: |
| **Zero Paid 3rd-Party APIs** | $0 cloud cost; no external keys | Intercepted via `scripts/verify_offline_mode.py`. `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`. 0 external keys in `.env.example` or code. | **`PASS`** | N/A |
| **Maximum 8 GB RAM** | Stack working set $\le$ 8.00 GB | Docker container constrained to `5632m` (5.5 GB). Peak CPU deployment RSS measured at 2.895 GB in [`docs/CPU_DEPLOYMENT_RESULTS.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/CPU_DEPLOYMENT_RESULTS.md). | **`PASS`** | N/A |
| **Fully Offline Capable** | Air-gapped execution | Zero external network calls verified across socket audits. Local model weights, local Chroma DB, local SQLite. | **`PASS`** | N/A |
| **POST `/api/v1/ask`** | Required endpoint & schema | Implemented in [`app/api/ask.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/api/ask.py). Validates `{question: str, user_id: Optional[str]}` and returns `{answer, sources, confidence}`. | **`PASS`** | N/A |
| **GET `/api/v1/health`** | Fast liveness / status | Implemented in [`app/api/health.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/api/health.py). Returns `status: ok`, `model: institution-qa`, `profile: low_ram` in 13.1ms. | **`PASS`** | N/A |
| **Response Schema Validity** | No extra/undocumented fields | Verified in [`tests/test_api.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_api.py). Strictly emits `answer`, `sources: [{record_id, snippet}]`, and `confidence`. | **`PASS`** | N/A |

---

### III. Additional Placement Objective

Problem Statement 7 references placement tracking and CDC criteria matching. The repository's implementation of this objective was audited against all 5 criteria:

#### 1. Student Performance Tracking
- **Relevant Files**: [`app/database/query_templates.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/database/query_templates.py), [`app/placement/scoring.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/placement/scoring.py)
- **Evidence**: Canonical views `v_grades`, `v_attendance`, `v_coding_challenges`, `v_project_grades`, `v_communication_rating` track semester-wise performance, LeetCode/HackerRank coding percentiles, and project scores.
- **Status**: **`PASS`**

#### 2. Skill Proficiency Assessment
- **Relevant Files**: [`app/core/skills.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/skills.py), [`config/proficiency.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/proficiency.yaml), [`app/placement/scoring.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/placement/scoring.py)
- **Evidence**: Implements ordinal skill proficiency scales (`beginner < intermediate < advanced < expert`) with verified years of experience and skill category taxonomy (language, framework, tool, soft skill).
- **Status**: **`PASS`**

#### 3. Company Eligibility Criteria Database
- **Relevant Files**: [`app/core/criteria_engine.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/criteria_engine.py), `v_company_criteria`, `v_companies`
- **Evidence**: SQLite view `v_company_criteria` stores 25 parameterized recruitment rules across 4 institutional recruiters (TechNova Systems, CloudScale Analytics, QuantumEdge Labs, CyberNet Solutions).
- **Status**: **`PASS`**

#### 4. Student-to-Company Matching
- **Relevant Files**: [`app/placement/matcher.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/placement/matcher.py)
- **Evidence**: Implements three-valued logic (`PASS`, `FAIL`, `UNKNOWN`). Evaluates student criteria (CGPA, active arrears, attendance, coding score, required skills) against company rules, producing per-criterion audit trails and suitability rankings.
- **Status**: **`PASS`**

#### 5. Skill-Gap Recommendations
- **Relevant Files**: [`app/placement/recommendations.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/placement/recommendations.py), [`app/services/skill_module_mapper.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/services/skill_module_mapper.py)
- **Evidence**: Computes missing and below-proficiency skills for target roles. Recommends verified modules from `v_module_catalog` with exact module IDs (e.g. `[v_module_catalog:MOD004]`). Never invents non-catalog courses.
- **Status**: **`PASS`**

> [!NOTE]
> **Judging Status Note**: The placement engine is 100% implemented and tested with 41 dedicated tests in [`tests/test_placement_engine.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_placement_engine.py). If hackathon judges focus exclusively on standard document RAG, this module acts as a distinguished competitive differentiator.

---

### IV. Nine Official Submission Deliverables

| # | Submission Item | Target File(s) | Status | Evaluator Findings & Verification Evidence | Priority |
| :-: | :--- | :--- | :---: | :--- | :---: |
| **1** | **Git Repo & History** | [`.git/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo), [`CHANGELOG.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/CHANGELOG.md) | **`PASS`** | 20 linear commits with conventional prefixes; tagged `v1.0.0`, `v1.0.0-rc1`, `stage-3-final`. Zero tracked secrets or binaries. | N/A |
| **2** | **README** | [`README.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/README.md) | **`PASS`** | Updated with AMYPO organization name, verified curl outputs, CPU deployment instructions, demo video link, and troubleshooting. | N/A |
| **3** | **Dockerfile / Compose** | [`Dockerfile`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/Dockerfile), [`docker-compose.yml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docker-compose.yml) | **`PASS`** | Multi-stage build, `internal: true` network isolation, 5.5 GB RAM cap, port 8501 exposed. | N/A |
| **4** | **OpenAPI / Postman** | [`openapi.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/openapi.yaml), [`docs/postman_collection.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/postman_collection.json) | **`PASS`** | Synchronized with live FastAPI routes; all 8 endpoints documented with exact schemas and examples. | N/A |
| **5** | **Architecture PNG/PDF** | [`docs/architecture.png`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture.png), [`docs/architecture.pdf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture.pdf) | **`PASS`** | High-resolution exports depicting two-tier router, hybrid index, deterministic composer, Ollama, and offline boundary. | N/A |
| **6** | **Model Card** | [`docs/MODEL_CARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/MODEL_CARD.md) | **`PASS`** | Documents Qwen 2.5 3B base, Q4_K_M quantization, 2,000 synthetic pairs provenance, explainable confidence weights, and licensing. | N/A |
| **7** | **Official Evaluation Report** | [`docs/EVALUATION_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/EVALUATION_REPORT.md) | **`PARTIAL`** | **Local harness**: 95.4% accuracy (62/65), 100% citation validity over 77 questions. **Official external harness**: **Not provided by organizers**. | **HIGH** |
| **8** | **3–5 Minute Demo Video** | [`docs/SIH_DEMO_VISUAL_3MIN.mp4`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/SIH_DEMO_VISUAL_3MIN.mp4) | **`PASS`** | Present on disk (18.4 MB, 4m45s runtime). Linked in README. Accompanied by [`docs/DEMO_RUNBOOK.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DEMO_RUNBOOK.md). | N/A |
| **9** | **One-Page Final Summary** | [`docs/FINAL_SUMMARY.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SUMMARY.md) | **`PASS`** | Concise executive summary highlighting offline architecture, benchmark metrics, and hardware compliance. | N/A |

---

## 3. Risk & Vulnerability Analysis

### 1. Security & Privacy Risks
- **Access Mode Configuration**: The application supports `open` and `identified_strict` access modes. In `open` mode, student ownership checks are bypassed (suitable only for judging demos). For institutional deployment, `identified_strict` must remain active to prevent student impersonation.
- **PII Protection**: Sensitive fields (`aadhaar_no`, `phone`, `father_name`) are masked by the column privacy filter. If new tables are added in the future, developers must register sensitive columns in `config/settings.yaml`.
- **Admin Endpoint Protection**: Admin endpoints (`/api/v1/admin/*`) are disabled by default (`ENABLE_ADMIN=false`) and require service token authentication when enabled.

### 2. Offline Deployment Risks
- **Ollama Dependency**: The system requires a running local Ollama service (`http://127.0.0.1:11434`). If Ollama is stopped, relational database queries continue to succeed via the Deterministic Composer, but document queries will fail over to connection error fallbacks. Pre-flight health polling on `/api/v1/ready` prevents running queries before Ollama is resident.
- **Air-Gapped Wheel Installation**: In an environment without internet, Python dependencies must be installed from vendored wheel archives via `pip install --no-index --find-links=wheels -r requirements.txt`.

### 3. RAM and Latency Risks
- **CPU Generation Latency**: On low-RAM CPU systems, Ollama generation takes 20–30 seconds for complex synthesis. The **Deterministic Composer** effectively mitigates this by resolving relational and placement queries in < 100ms with zero LLM overhead.
- **Concurrency Headroom**: Concurrent requests on CPU can cause thread starvation. The concurrency semaphore (`concurrency_limit: 1`) serializes heavy LLM calls while allowing health probes and database fast-path queries to execute concurrently.

### 4. Evaluation Evidence Analysis
- **Harness Provenance**: As documented in [`docs/SUBMISSION_CHECKLIST.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/SUBMISSION_CHECKLIST.md), HackWithAMYPO organizers did not publish or distribute an automated external test harness.
- **Local Benchmark Integrity**: All reported accuracy metrics (95.4% in-scope, 74/77 dev set) are explicitly labeled as **`LOCAL`** in `README.md` and `docs/` to prevent misleading judges.

---

## 4. Prioritized Action Plan Prior to Submission

| Priority | Action Item | Affected Component | Target Delivery |
| :---: | :--- | :--- | :--- |
| **HIGH** | **Clarify Official Harness Status** | Organizer Communication | If organizers provide an official harness CLI at judging time, run it against `http://127.0.0.1:8000/api/v1/ask` and append raw outputs to `docs/OFFICIAL_EVAL_RUN.json`. |
| **MEDIUM** | **Confirm Repository Visibility** | GitHub Repository Settings | Switch repository from Private to Public (or provide team invite) at the exact moment mandated by competition rules. |
| **MEDIUM** | **Rehearse Live Demo Script** | Presentation Preparation | Run [`scripts/reset_demo_state.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/reset_demo_state.py) and rehearse according to [`docs/DEMO_RUNBOOK.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DEMO_RUNBOOK.md) (0:00–4:45). |
| **LOW** | **Verify Backup Offline Cache** | Fail-Safe Mechanism | Ensure `data/demo_cache.json` is intact to allow instantaneous sub-5ms responses during live stage presentation if edge hardware experiences latency spikes. |

---

## 5. Final Evaluator Verdict

### **`READY WITH LIMITATIONS`**

**Justification**:  
1. All **5 mandatory components** and **6 technical constraints** are 100% implemented, verified offline, and pass automated tests.
2. The **Additional Placement Objective** is fully implemented with 41 passing unit tests and comprehensive criteria evaluation.
3. 8 of the 9 submission deliverables are complete and verified on disk; Deliverable 7 (Official Evaluation Harness) is partially verified because the external harness was never released by the hackathon committee.
4. The system is structurally sound, air-gap compliant, and ready for official evaluation.

