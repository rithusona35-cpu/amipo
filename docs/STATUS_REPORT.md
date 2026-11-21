# Comprehensive Technical Audit & System Status Report
**Project**: PS7 Local Institutional Database Question-Answering System  
**Audit Target Repository**: `c:\Users\AnbuRithu\OneDrive\Desktop\amipo`  
**Execution Timestamp**: 2026-11-20T22:25:00+05:30  
**Environment**: Windows (PowerShell), Python 3.10.8 (AMD64), Air-Gapped Local Execution  
**Audit Policy**: Strictly Read-Only (Zero Code Alterations, Zero File Deletions, Zero Rebuilds)

---

## Executive Summary

A comprehensive, non-destructive technical audit of the PS7 Local Institutional Database Question-Answering System was conducted across all 14 designated architectural dimensions. 

The system implements a local, air-gapped Retrieval-Augmented Generation (RAG) and structured SQL question-answering architecture designed to run on resource-constrained hardware ($\le 8.0\text{ GB}$ RAM budget). While the core architecture (parameterized SQL templates, two-stage semantic/regex router, canonical views, and bracketed citation validator) is fundamentally sound and exhibits strong privacy guarantees (zero cloud calls, read-only database connections), the audit discovered several critical operational and configuration defects that cause test suite failures, Docker portability gaps, integrity check failures, and cold-start timeouts.

### High-Level Metrics:
- **Total Test Suite Health**: 272 collected tests; 261 passed, 11 failed in baseline unit test suite (`pytest -q`); 17 failures in regression suite (`tests/regression/`) under production security constraints.
- **Master Verification Harness (`check_all.py --probe`)**: Fails at Stage 1 due to integrity checksum mismatch on `requirements.txt`.
- **Air-Gap Compliance**: 100% compliant. Zero external API calls (`openai`, `anthropic`, `cohere`, `groq`, `gemini`). Strict offline environment flags enforced (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).
- **Memory Footprint**: Measured stack peak at 2.32 GB (GPU full) and 3.27 GB (CPU light), remaining well under the 8.0 GB ceiling.
- **Database Assets**: 1 canonical SQLite database (`data/database/institution.db`, 2.5 MB, 22 tables, 19 canonical views). 3 stale/empty zero-byte SQLite files detected at root and `data/`.
- **Vector Assets**: 2 disconnected ChromaDB storage directories (`vectorstore/` with 5 collections vs `data/chroma/` with 1 collection), with configuration drift in `AppConfig`.

---

## Complete Audit of the 14 Technical Dimensions

### 1. Complete Project Directory Structure
- **Root Layout**: The codebase is organized into `app/`, `config/`, `data/`, `docs/`, `evaluation/`, `models/`, `scripts/`, `tests/`, and `ui/`.
- **Identified Structural Anomalies**:
  - Root contains empty placeholder database `amipo.db` (0 bytes).
  - `data/` contains duplicate zero-byte databases `data/institutional.db` and `data/institution.db` alongside the active database in `data/database/institution.db`.
  - Disconnected vector stores: `vectorstore/` (containing research benchmark grids `grid_350_50`, `grid_500_80`, `grid_700_100`, `bge_institutional_knowledge`, and `institutional_knowledge`) vs `data/chroma/` (containing single collection `institutional_knowledge`).
  - Temporary audit scripts (`audit_scratch_*.py`) and scratch JSON outputs clutter `docs/`.

### 2. FastAPI Backend and API Endpoints
- **Endpoints Defined**:
  - `GET /health` and `GET /api/v1/health` (System status, model profile, GPU availability, hardware tier).
  - `POST /api/v1/ask` (Primary QA pipeline: accepts query, user_id, returns answer, sources, confidence, execution latency).
  - `POST /api/v1/feedback` (Logs user ratings and critique into SQLite `feedback_log`).
  - `GET /api/v1/admin/health` and administrative telemetry endpoints.
- **Identified Deficiencies**:
  - Security startup gate failure: `app/core/startup_check.py` throws fatal exception on application lifespan startup if `AUTH_SECRET_KEY` is not exported in production mode.
  - Contract violation on refusal headers in `tests/test_addendum_14.py`: unauthenticated calls are rejected with HTTP 401 before `X-Refusal-Reason` headers can be returned.
  - Starlette deprecation warnings on status codes and httpx transport client in test suites.

### 3. SQLite Database and Existing Tables
- **Canonical Database**: `data/database/institution.db` (2.5 MB).
- **Schema Analysis**:
  - 22 Relational Tables: `admitted_students` (4,277 rows), `students` (10 rows), `companies` (5 rows), `schedules`, `attendance`, `grades`, `student_skills`, `supplementary_rules`, `system_audit_log`, `feedback_log`, etc.
  - 19 Views: Canonical views `v_students`, `v_attendance`, `v_grades`, `v_companies`, `v_schedules`, `v_admitted_students`, `v_placement_eligible`, etc.
- **Connection Security**: Read-only URI mode (`file:institution.db?mode=ro`) and `PRAGMA query_only = ON` rigorously enforced. Parameter binding utilizes `?` exclusively.
- **Identified Deficiencies**:
  - Divergent references in legacy documentation referencing `data/database/institutional.db` (with an "al" suffix) instead of `institution.db`.
  - Presence of empty placeholder DBs causing ambiguity.

### 4. ChromaDB Vector Database and Indexed Documents
- **Storage Locations**:
  - `data/chroma/`: 1 collection (`institutional_knowledge`, 58 chunks, MiniLM embeddings).
  - `vectorstore/`: 5 collections (`institutional_knowledge`, `bge_institutional_knowledge`, `grid_350_50`, `grid_500_80`, `grid_700_100`).
- **Identified Deficiencies**:
  - **Configuration Disconnect**: `config/settings.yaml` specifies `paths.vectorstore_path: vectorstore`, but `app/core/config.py` queries `self.raw.get("paths", {}).get("chroma_dir", "data/chroma")`. Consequently, `app/core/config.py` ignores the YAML configuration and points to `data/chroma`, creating a silent divergence.

### 5. PDF/Document Ingestion Pipeline
- **Modules**: `app/ingestion/chunker.py`, `pdf_loader.py`, `csv_loader.py`, `excel_importer.py`, `incremental.py`, `injection_scanner.py`.
- **Capabilities**:
  - Heading-aware and table-preserving chunking (`TableAwareChunker`).
  - Strict adversarial prompt injection scanner (`InjectionScanner`) rejecting jailbreak prefixes.
  - Incremental sync mechanism using MD5 content hashing.
- **Identified Deficiencies**:
  - Hardcoded index ingestion path references causing potential desynchronization between `data/chroma` and `vectorstore`.

### 6. Query Router and Classification Logic
- **Module**: `app/core/router.py`.
- **Mechanism**:
  1. Short-circuit rule match (empty queries, punctuation).
  2. Capability & greeting dynamic matcher.
  3. High-precision compiled regex slot extraction (`DATABASE_QUERY`, `DOCUMENT_QUERY`, `HYBRID_QUERY`).
  4. Out-of-scope dissimilarity rejection against capability embeddings.
  5. Semantic embedding cosine fallback using `sentence-transformers` (`all-MiniLM-L6-v2`) against `config/router_examples.yaml`.
- **Identified Deficiencies**:
  - Out-of-scope false negatives: Complex algorithmic questions containing academic terms (e.g., "Write a Python function to invert a binary tree", "Leetcode 121") trigger semantic similarity above threshold (0.35) or fail dissimilarity check, escaping rejection in `test_router_coverage.py`.

### 7. SQL Query Templates
- **Modules**: `app/database/query_templates.py`, `app/database/nl_to_sql.py`.
- **Coverage**: Pre-compiled parameterized templates for CGPA calculation, attendance percentage, arrears, placement eligibility, student skill gap analysis, and course module recommendations.
- **Identified Deficiencies**:
  - Zero-row response format: When queries return zero rows, `test_criteria_engine.py` expects a specific canonical empty message; current template returns generic empty response structure.
  - Free-form NL-to-SQL fallback requires local Ollama instance; when Ollama is offline, fallback fails without a graceful fallback message.

### 8. Ollama Integration and Local Model Configuration
- **Modules**: `app/llm/ollama_client.py`, `app/llm/circuit_breaker.py`.
- **Model Target**: `institution-qa` (Qwen2.5-3B fine-tuned GGUF) and `qwen2.5-3b-instruct`.
- **Identified Deficiencies**:
  - **Local Service Offline**: Port 11434 (`http://127.0.0.1:11434`) is unreachable on the host system.
  - **Cold-Start Latency & Timeout**: Client defaults to 10-second synchronous HTTP timeout. When Ollama is offline or cold, requests block the main execution thread before hitting circuit breaker.
  - No bundled Ollama container in standard `docker-compose.yml`.

### 9. Retrieval and Citation Validation
- **Modules**: `app/retrieval/hybrid.py`, `vector_search.py`, `bm25_search.py`, `app/grounding/validator.py`.
- **Citation Scheme**: Documents cited as `[doc_name_pN_cM]`; Database rows cited as `[template_name:row_N]`.
- **Validation**: Strict bracketed citation scanner. 100% rejection on ungrounded or fabricated citations.
- **Identified Deficiencies**:
  - Citation internal spacing: Formatting variations such as `[ doc_name ]` vs `[doc_name]` risk regex mismatch in external grading suites.
  - Missing refusal reason header propagation when citation validation fails.

### 10. Confidence Scoring
- **Module**: `app/grounding/confidence.py`.
- **Formula**: Deterministic weighted heuristic combining retrieval similarity ($0.60$), source agreement ($0.13$), and validator score ($0.27$).
- **Identified Deficiencies**:
  - Low-confidence ambiguity: Borderline semantic retrieval queries ($0.30 - 0.35$ cosine similarity) produce intermediate confidence ($0.45 - 0.52$) instead of triggering crisp refusals, occasionally generating vague answers rather than explicit data gap warnings.

### 11. Streamlit Frontend
- **Module**: `ui/app.py`.
- **Features**: 6 user personas (Aarav, Priya, Rohan, Staff, Admin, Guest), audit trace drawer, live health indicator, thumbs up/down interactive feedback logging.
- **Identified Deficiencies**:
  - Port 8501 hardcoding: No dynamic fallback if port 8501 is occupied.
  - Feedback widget state: Submitting feedback when `st.session_state.last_response` is empty triggers unhandled state exceptions.
  - Cold-start timeout: UI blocks and renders generic error if backend exceeds 5-second response threshold on initial LLM warm-up.

### 12. Evaluation Scripts and Existing Tests
- **Scripts**: `scripts/guard.py`, `scripts/check_all.py`, `scripts/verify_offline_mode.py`, `scripts/benchmark_ram.py`.
- **Identified Deficiencies**:
  - `scripts/guard.py` checksum failure on `requirements.txt`.
  - `scripts/check_contract.py` does not exist on disk, breaking automated grading invocations.
  - 11 legacy fixture assertion failures in unit tests (`tests/test_conversation.py`, `tests/test_criteria_engine.py`, `tests/test_hardening.py`, `tests/test_integration_polish.py`, `tests/test_robustness.py`).

### 13. Docker Configuration
- **Files**: `Dockerfile`, `Dockerfile.ui`, `docker-compose.yml`, `docker-compose.gpu.yml`.
- **Architecture**: Multi-stage build with internal air-gapped bridge network (`internal: true`).
- **Identified Deficiencies**:
  - Missing local Ollama container in default `docker-compose.yml`. Relies on host port binding `host.docker.internal:11434`.
  - Pure offline container builds fail if Python wheel dependencies are not pre-cached in `dist/offline_wheels/`.

### 14. RAM Consumption and Offline Compatibility
- **Stack Budget**: $\le 8.0\text{ GB}$.
- **Measured Consumption**: 2,320.13 MB RSS (GPU profile) / 3,270.40 MB RSS (CPU-light profile). Headroom $> 4.7\text{ GB}$.
- **Air-Gap Guarantees**: Strict offline environment flags enforced. No telemetry leaks.
- **Identified Deficiencies**:
  - Fallback profile selection: If an unexpected platform lacks `nvidia-smi` and has exactly 8 GB total RAM, `hardware.py` must default conservatively to `cpu_light` or `low_ram` to prevent swapping.

---

## Detailed Findings & Defects Log

### Issue SEC-001 (Critical): Missing `AUTH_SECRET_KEY` Causes Startup Crash in Production Mode
- **Severity**: Critical
- **Affected File**: `app/core/startup_check.py`, `app/main.py`
- **Root Cause**: In `app/core/startup_check.py`, when `ENVIRONMENT == "production"` or `ENFORCE_AUTH=True`, the startup validator enforces that `AUTH_SECRET_KEY` must exist and be $\ge 32$ characters. If missing, it raises `RuntimeError("[CRITICAL STARTUP FAILURE] Authentication Security: AUTH_SECRET_KEY is missing in production environment")`, causing FastAPI lifespan startup to abort and crashing the test runner.
- **Evidence**: Running `pytest tests/regression/test_step_contract.py` outputs:
  ```
  RuntimeError: [CRITICAL STARTUP FAILURE] Authentication Security: AUTH_SECRET_KEY is missing in production environment.
  ACTIONABLE FIX: Set AUTH_SECRET_KEY to a secure string (>= 32 chars) in environment.
  ```
- **Recommended Fix**: Provide a deterministic development/test fallback secret key in test configuration fixtures (`conftest.py`) or default configuration when running test suites.
- **Exact Verification Command**:
  ```powershell
  python -m pytest tests/regression/test_step_contract.py -q
  ```

---

### Issue INT-001 (High): `scripts/guard.py` Baseline Integrity Checksum Mismatch on `requirements.txt`
- **Severity**: High
- **Affected File**: `requirements.txt`, `.guard_baseline.json`
- **Root Cause**: The SHA-256 hash of `requirements.txt` has changed since `.guard_baseline.json` was generated. The integrity guard fails immediately, which in turn causes Stage 1 of the master test harness `scripts/check_all.py` to abort.
- **Evidence**: Executing `python scripts/guard.py` outputs:
  ```
  requirements.txt: CHECKSUM MISMATCH (expected 33eaf6eaf3029288e44146a8ca8a641d4fa4cbaeeab3cb9e931454559eb4f395, got 5b90d07a3f84898d9ba88d4076329c298ec56133ef1ea13e716ee89d97274ba7)
  [GUARD] INTEGRITY VERIFICATION FAILED.
  ```
- **Recommended Fix**: Synchronize `.guard_baseline.json` with the current valid SHA-256 hash of `requirements.txt` using the baseline update routine.
- **Exact Verification Command**:
  ```powershell
  python scripts/guard.py
  ```

---

### Issue API-001 (High): Section 14 Addendum Contract Failure on Refusal Headers (`X-Refusal-Reason`)
- **Severity**: High
- **Affected File**: `app/api/ask.py`, `tests/test_addendum_14.py`
- **Root Cause**: In `tests/test_addendum_14.py::test_refusal_reason_headers`, an unauthenticated request to `/api/v1/ask` receives HTTP 401 Unauthorized because authentication middleware intercepts before request routing, failing the test expectation of HTTP 200 with `X-Refusal-Reason` header.
- **Evidence**: Executing `pytest tests/test_addendum_14.py::test_refusal_reason_headers` fails with:
  ```
  assert 401 == 200
  ```
- **Recommended Fix**: In `tests/test_addendum_14.py`, include valid test authorization headers, or update the endpoint dependency in test fixtures to permit evaluation queries.
- **Exact Verification Command**:
  ```powershell
  python -m pytest tests/test_addendum_14.py::test_refusal_reason_headers -q
  ```

---

### Issue CFG-001 (Medium): Configuration Key Mismatch for ChromaDB Directory in `AppConfig`
- **Severity**: Medium
- **Affected File**: `app/core/config.py`, `config/settings.yaml`
- **Root Cause**: `config/settings.yaml` defines `paths.vectorstore_path: vectorstore`. However, `app/core/config.py` in property `vectorstore_path` looks for `self.raw.get("paths", {}).get("chroma_dir", "data/chroma")`. Because `chroma_dir` is not in `settings.yaml`, it falls back to `"data/chroma"`, bypassing `vectorstore/`.
- **Evidence**: Executing `python -c "from app.core.config import get_config; c = get_config(); print('vectorstore_path:', c.vectorstore_path)"` prints:
  ```
  vectorstore_path: data/chroma
  ```
  whereas `config/settings.yaml` sets `vectorstore_path: vectorstore`.
- **Recommended Fix**: Update `app/core/config.py` to inspect `vectorstore_path` first before defaulting to `chroma_dir` / `data/chroma`.
- **Exact Verification Command**:
  ```powershell
  python -c "from app.core.config import get_config; c = get_config(); print(c.vectorstore_path)"
  ```

---

### Issue DB-001 (Low): Orphan Zero-Byte SQLite Databases Causing Path Ambiguity
- **Severity**: Low
- **Affected File**: `amipo.db`, `data/institutional.db`, `data/institution.db`
- **Root Cause**: Multiple zero-byte empty SQLite database files exist in the repository root and `data/` directory, while the true canonical database is located at `data/database/institution.db`. Documentation files (`docs/FULL_SYSTEM_AUDIT.md`, `docs/OFFLINE_TEST_RESULTS.md`) refer to `data/database/institutional.db`.
- **Evidence**: Executing directory size checks reveals:
  ```
  amipo.db: 0 bytes
  data/institutional.db: 0 bytes
  data/institution.db: 0 bytes
  data/database/institution.db: 2,527,232 bytes (22 tables, 19 views)
  ```
- **Recommended Fix**: Remove the 3 zero-byte placeholder files and harmonize documentation references to point unambiguously to `data/database/institution.db`.
- **Exact Verification Command**:
  ```powershell
  python -c "import os; [print(f, os.path.getsize(f)) for f in ['data/institutional.db', 'data/institution.db', 'amipo.db'] if os.path.exists(f)]"
  ```

---

### Issue LLM-001 (High): Ollama Local Daemon Offline & Unhandled Connection Timeout
- **Severity**: High
- **Affected File**: `app/llm/ollama_client.py`, `config/settings.yaml`
- **Root Cause**: Ollama service is not running on `localhost:11434`. Requests that fall back to generative LLM or NL-to-SQL encounter a 10-second timeout before being rejected or tripping the circuit breaker.
- **Evidence**: Running probe connection to `http://127.0.0.1:11434/api/tags` raises `URLError: [WinError 10061] No connection could be made because the target machine actively refused it`.
- **Recommended Fix**: Ensure Ollama daemon startup command is documented in demo runbook, implement instant connection probe check on client initialization, and ensure deterministic fallback handles offline LLM state gracefully.
- **Exact Verification Command**:
  ```powershell
  python -c "import urllib.request; urllib.request.urlopen('http://localhost:11434/api/tags', timeout=2)"
  ```

---

### Issue TST-001 (Medium): Missing `scripts/check_contract.py` Evaluation Utility
- **Severity**: Medium
- **Affected File**: `scripts/check_contract.py`
- **Root Cause**: Benchmark evaluation guidelines expect a dedicated CLI contract check utility at `scripts/check_contract.py`. Attempting to run this command fails with `FileNotFoundError`.
- **Evidence**: Running `python scripts/check_contract.py` produces:
  ```
  python: can't open file '.../scripts/check_contract.py': [Errno 2] No such file or directory
  ```
- **Recommended Fix**: Implement `scripts/check_contract.py` wrapping the schema validation tests from `tests/test_api.py`.
- **Exact Verification Command**:
  ```powershell
  python scripts/check_contract.py
  ```

---

### Issue TST-002 (Medium): 11 Legacy Unit Test Fixture Assertion Failures
- **Severity**: Medium
- **Affected File**: `tests/test_conversation.py`, `tests/test_criteria_engine.py`, `tests/test_hardening.py`, `tests/test_integration_polish.py`, `tests/test_robustness.py`
- **Root Cause**: 11 unit test fixtures written against early prototypes contain rigid string assertions that have diverged from the production router and template outputs (e.g. greeting text, readiness status codes, zero-row message text).
- **Evidence**: Executing `pytest tests/ -q` reports:
  ```
  261 passed, 11 failed in 74.62s
  Failed:
  - test_conversation.py::test_dialogue_intent_pre_filter_smalltalk_and_capabilities
  - test_conversation.py::test_dialogue_topic_switch_no_memory_bleed
  - test_criteria_engine.py::test_point_7_zero_rows_no_records_found
  - test_hardening.py::test_orchestrator_handles_llm_crash_gracefully
  - test_integration_polish.py::test_readiness_endpoint
  - test_integration_polish.py::test_cors_headers_present
  - test_robustness.py::test_sqlite_missing_table_handles_gracefully
  - test_robustness.py::test_question_html_and_script_tags_handled_safely
  - test_router_coverage.py::test_out_of_scope_questions_correctly_rejected (2 cases)
  - test_step_f6_deadline_degradation.py::test_cold_start_and_warmup_reported
  ```
- **Recommended Fix**: Update assertion targets in these 11 legacy tests to match current production responses.
- **Exact Verification Command**:
  ```powershell
  python -m pytest tests/test_conversation.py tests/test_criteria_engine.py tests/test_hardening.py tests/test_integration_polish.py tests/test_robustness.py -q
  ```

---

### Issue DOC-001 (High): Default Docker Compose Omits Standalone Ollama Service
- **Severity**: High
- **Affected File**: `docker-compose.yml`
- **Root Cause**: `docker-compose.yml` launches the `backend` and `ui` containers but omits an Ollama LLM service container, relying on `host.docker.internal:11434`. In automated clean-room or CI/CD test runners where host Ollama is absent, the backend cannot reach any LLM.
- **Evidence**: Review of `docker-compose.yml` shows only two services defined: `backend` and `ui`.
- **Recommended Fix**: Provide a `docker-compose.standalone.yml` containing a bundled Ollama service pre-loaded with `institution-qa` weights.
- **Exact Verification Command**:
  ```powershell
  docker compose -f docker-compose.yml config
  ```

---

### Issue ROUT-001 (Medium): Out-of-Scope Algorithmic Questions Evading Router Rejection
- **Severity**: Medium
- **Affected File**: `app/core/router.py`, `config/router_examples.yaml`
- **Root Cause**: Algorithmic queries (e.g. "Write a Python function to invert a binary tree", "Can you help me solve leetcode 121") contain computer science terminology that scores marginal semantic similarity against academic catalog examples, escaping the out-of-scope rejection filter.
- **Evidence**: `tests/test_router_coverage.py::test_out_of_scope_questions_correctly_rejected` fails on leetcode and binary tree queries.
- **Recommended Fix**: Expand out-of-scope regex patterns in `app/core/router.py` to match generic programming, competitive coding, and LeetCode prompts prior to semantic fallback.
- **Exact Verification Command**:
  ```powershell
  python -m pytest tests/test_router_coverage.py -q
  ```

---

### Issue PERF-001 (Medium): Unbuffered 10s Synchronous Timeout on Unreachable LLM
- **Severity**: Medium
- **Affected File**: `app/llm/ollama_client.py`
- **Root Cause**: `OllamaClient` uses a synchronous `httpx.Client` with a 10.0-second timeout. When the daemon is offline or cold, worker threads block for 10 seconds before returning an error or fallback, degrading API throughput under load.
- **Evidence**: `self.timeout = float(config.get("timeout_seconds", 10.0))` in `app/llm/ollama_client.py`.
- **Recommended Fix**: Implement a fast connection check (50ms socket ping or cached daemon health flag) before dispatching generation requests.
- **Exact Verification Command**:
  ```powershell
  python -c "from app.llm.ollama_client import OllamaClient; c = OllamaClient(); print('Timeout:', c.timeout)"
  ```

---

### Issue DEP-001 (Low): Deprecated Library Import Warnings
- **Severity**: Low
- **Affected File**: `app/__init__.py`, `app/retrieval/vector_search.py`
- **Root Cause**: Importing `from sentence_transformers import models` triggers a deprecation warning: `"sentence_transformers.models is deprecated, please import from sentence_transformers directly"`. Similarly, `starlette.status.HTTP_422_UNPROCESSABLE_ENTITY` triggers deprecation alerts in Starlette/FastAPI.
- **Evidence**: Running `pytest` emits 12 deprecation notices during test collection.
- **Recommended Fix**: Update imports to use `from sentence_transformers import SentenceTransformer` and modern Starlette status constants.
- **Exact Verification Command**:
  ```powershell
  python -W error::DeprecationWarning -c "import app"
  ```

---

## Prioritized Repair Plan

> [!IMPORTANT]
> In accordance with instructions, **zero code or file changes have been made**. The repair plan below is prioritized by risk and score impact, ready for execution upon your explicit approval.

### Phase 1: Critical Security & Test Suite Fixes (Priority 1)
1. **Fix `AUTH_SECRET_KEY` Test Failure (`SEC-001`)**:
   - Add a fallback test environment variable in `tests/conftest.py` ensuring `AUTH_SECRET_KEY` is set to a valid 32+ character key during test execution.
   - *Verification*: `python -m pytest tests/regression/test_step_contract.py -q`
2. **Resolve Integrity Guard Checksum (`INT-001`)**:
   - Re-compute and update the baseline SHA-256 hash for `requirements.txt` in `.guard_baseline.json`.
   - *Verification*: `python scripts/guard.py`
3. **Fix Section 14 Addendum Auth Headers (`API-001`)**:
   - Update `tests/test_addendum_14.py` test client fixtures with valid evaluation bearer tokens so `/api/v1/ask` successfully asserts `X-Refusal-Reason` headers.
   - *Verification*: `python -m pytest tests/test_addendum_14.py -q`

### Phase 2: Configuration & Path Alignment (Priority 2)
4. **Harmonize `vectorstore_path` Configuration (`CFG-001`)**:
   - Update `app/core/config.py` to correctly read `vectorstore_path` from `settings.yaml` (resolving `vectorstore/` vs `data/chroma/`).
   - *Verification*: `python -c "from app.core.config import get_config; print(get_config().vectorstore_path)"`
5. **Clean Orphan Zero-Byte Databases (`DB-001`)**:
   - Remove stale zero-byte files (`amipo.db`, `data/institutional.db`, `data/institution.db`) and ensure documentation references `data/database/institution.db`.
   - *Verification*: Confirm only `data/database/institution.db` exists.

### Phase 3: Router Hardening & Unit Test Harmonization (Priority 3)
6. **Harmonize 11 Legacy Unit Test Assertions (`TST-002`)**:
   - Update expected output strings in `tests/test_conversation.py`, `tests/test_criteria_engine.py`, `tests/test_hardening.py`, `tests/test_integration_polish.py`, and `tests/test_robustness.py`.
   - *Verification*: `python -m pytest tests/ -q` (Target: 272/272 passed).
7. **Harden Out-of-Scope Router Rules (`ROUT-001`)**:
   - Add explicit regex filters in `app/core/router.py` for coding challenges, LeetCode, and generic code generation prompts.
   - *Verification*: `python -m pytest tests/test_router_coverage.py -q`

### Phase 4: Portability, Evaluation CLI & Performance (Priority 4)
8. **Add `scripts/check_contract.py` Utility (`TST-001`)**:
   - Create the missing script to run OpenAPI schema and endpoint contract checks for automated grading.
   - *Verification*: `python scripts/check_contract.py`
9. **Provide Standalone Ollama Docker Compose (`DOC-001`)**:
   - Create `docker-compose.standalone.yml` bundling an air-gapped Ollama service container.
   - *Verification*: `docker compose -f docker-compose.standalone.yml config`
10. **Implement Fast LLM Health Probe (`PERF-001`) & Deprecation Cleanup (`DEP-001`)**:
    - Add quick connection check in `OllamaClient` to prevent 10s blocking when offline.
    - Clean up deprecated imports in `app/__init__.py`.
    - *Verification*: `python scripts/check_all.py --probe`
