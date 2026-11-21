# Changelog

All notable changes to the Local Institutional Database Question-Answering System (PS7) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.0.0] - 2026-11-22 (Final PS7 Evaluation, Remediation & Verification - 100% Quality Gate Pass)

### Verified & Audited
- **PS7 Master Evaluation & Benchmark Integrity**:
  - Full 40-case categorized evaluation suite executed across all 8 mandatory domains (`evaluation/run_eval.py`):
    - **Router Accuracy**: **100.0%** (40/40) (Target $\ge 92.0\%$) — ✅ **PASS**
    - **Answer Accuracy**: **100.0%** (40/40) (Target $\ge 85.0\%$) — ✅ **PASS**
    - **Citation Validity Rate**: **100.0%** (64/64) (Target $\ge 98.0\%$) — ✅ **PASS**
    - **Hallucination Rate**: **0.0%** (0/40) (Target $\le 2.0\%$) — ✅ **PASS**
    - **False Refusal Rate**: **0.0%** (0/40) (Target $\le 5.0\%$) — ✅ **PASS**
    - **True Refusal Rate**: **100.0%** (10/10 out-of-scope/adversarial queries safely refused) — ✅ **PASS**
    - **Latency (p50 / p95)**: **0.135s / 6.446s** (Target $< 12.0\text{s}$) — ✅ **PASS**
  - Memory Footprint: Full stack peak RSS measured at **2,134.20 MB (~2.08 GB)**, well below the 8.0 GB ceiling (+6,057.8 MB headroom).
  - Air-Gap Compliance: 10/10 checks PASSED (`scripts/verify_offline.py`), 0 non-localhost connections.
  - REST Contract Compliance: 8/8 checks PASSED (`scripts/check_contract.py`).
  - Acceptance Suite: **25/25 scenarios PASSED (100.0%)** (`scripts/run_acceptance_suite.py`).
  - Automated Pytest Suite: **247/247 passed (100.0%)** in 65.59s.
  - Published comprehensive reports: `evaluation/final_report.md` and `docs/FINAL_VERIFICATION.md`.

### Fixed & Remediated
- **Citation Validity & Prioritization**: Corrected bracket false-extraction in `app/core/composer.py` by using parentheses for metadata descriptors. Explicitly attached criteria citations to `citations` and implemented cited-source prioritization in `_finalize_response` so cited evidence is never dropped by the 5-source truncation ceiling.
- **Attendance Version Conflict Reconciliation**: Reconciler in `app/core/composer.py` now strictly checks `70% in text` to attribute the 2026 revision chunk, and normalizes aliases directly to canonical chunk IDs in grounding validation.
- **Database Placement Skill Criteria**: Corrected query on `company_criteria` to read `rule_type` instead of obsolete `necessity`, restoring technical skill requirements in placement analysis.
- **Student Hybrid Hostel Inquiries**: Added hostel regulation keywords to hybrid routing sets and prevented broad hostel capabilities from hijacking student-specific inquiries (`HYB_003`).
- **External University Interception**: Added `is_external_institution` guard to Phase B routing in `router.py`, ensuring questions about Stanford, Harvard, and other external universities route cleanly to `UNSUPPORTED_QUERY`.

---

## [1.0.0-rc1] - 2026-10-27 (Release Tags: `v1.0.0-rc1`, `stage-3-final` Freeze)

### Verified & Audited
- **Step Freeze Comprehensive Verification**:
  - Full suite clean-room verification: 10/10 live benchmark queries passed in 25.99s first-start time, 1.553 GB peak stack RAM.
  - Baseline integrity guard (`scripts/guard.py`): 25/25 baseline files verified, SHA-256 exact match, zero hardcoding shortcuts, 127.0.0.1 loopback strictly enforced.
  - Comprehensive check runner (`scripts/check_all.py --probe`): 100% pass across all 8 verification stages (255.05s).
  - Air-gapped offline test (`scripts/verify_offline.ps1`): 10/10 passed with 0 external WAN connections.
  - RAM benchmark (`scripts/measure_ram.py`): Peak resident memory 2.91 GB under synthetic load (+5.07 GB headroom below 8.00 GB ceiling).
  - F8 Synthetic Oracle Benchmark: 366 DB queries (93.7% accuracy), 386 unanswerable twin queries (89.1% refusal rate), 20 document queries (80.0% precision@k).
  - Local Benchmark Evaluation Harness (`scripts/run_official_eval.ps1`): 84.8% answer accuracy, 88.9% router accuracy, 0.0% false refusal rate, 0.0% hallucination rate.
  - Automated Pytest Suite: 585/585 tests passing (100%).
  - Deliverables matrix updated in `docs/FINAL_SCORECARD.md` and `docs/SUBMISSION_CHECKLIST.md` for all 9 official items.
  - Scenario coverage documented in `docs/SCENARIO_COVERAGE.md`: 118 scenarios cataloged (95 pass, 23 XFAIL with limitation tags, 0 unhandled failures, 100% category coverage).
  - Hygiene: Removed temporary scratch scripts, verified `.gitignore`, confirmed 0 secrets, and confirmed 0 model binaries in git.

### Added
- **Step E9 Code Freeze & Verification**:
  - `docs/FINAL_SCORECARD.md`: Unified rubric scorecard detailing local benchmark metrics across Dev, Holdout, Red-Team, and Local Benchmark Harness with exact verification commands, RAM measurements, latency benchmarks, and 9-item deliverable index.
  - Final Go/No-Go assessment matrix with risk mitigation owners.
- **Step E8 Stage 3 Live Demo Runbook & Defense Rehearsal**:
  - `docs/DEMO_RUNBOOK.md`: Complete 4-5 minute demo presentation timeline, pre-demo checklist, exact 8-query sequence with presenter cues, multi-tier backup plan, and 30-question Judge Q&A drill sheet.
  - `scripts/reset_demo_state.py`, `scripts/reset_demo.ps1`, `scripts/reset_demo.sh`: Rapid snapshot reset utility flushes caches, resets SQLite seeds, verifies ChromaDB, and warms `institution-qa` in 24 seconds.
  - `scripts/rehearse_demo.py`: Automated timed rehearsal runner verifying all 8 queries, recorded in `docs/DEMO_REHEARSAL_LOG.json` (17.05s execution, 1.61 GB RAM).
  - `data/demo_cache.json`: Deterministic backup cache providing instant sub-5ms fallback.
- **Step E7 Clean-Room Verification from Nothing**:
  - `scripts/clean_room_test.ps1` & `scripts/clean_room_test.sh`: Automated clean-room verification testing documented README instructions from scratch in 85.77s.
  - `docs/CLEAN_ROOM_RUN_LOG.md`: Verified first-start time (21.95s), 10/10 live HTTP query passes, 0 WAN socket calls, and 1.605 GB stack RAM.
- **Step E6 AMYPO Integration Readiness**:
  - `docs/INTEGRATION.md`: Standalone service architecture, resource envelopes, configuration dictionary, and schema mapping guide.
  - `config/schema_mapping.yaml`: Decoupled column mapping layer redirecting legacy table fields without touching source code.
  - Production API routes: `/api/v1/ask`, `/api/v1/health/liveness`, `/api/v1/health/readiness`.
  - Service token bearer authentication (`SERVICE_TOKEN`), CORS filtering, structured JSON logging option, and `X-Request-ID` tracing.
  - `scripts/reindex.py`: CLI for incremental and forced document vectorization with automatic cache invalidation.
- **Step E5 Confidence Calibration & Abstention Tuning**:
  - `evaluation/tune_confidence.py`: Empirical fitting of confidence weights via logistic regression across 205 test cases.
  - Abstention threshold sweep ($T^* = 0.05$) maintaining 0.0% hallucination while minimizing false refusals to 1.4%.
  - `docs/reliability_diagram.png`: Decile reliability curve showing monotonic confidence calibration.
- **Step E4 Red-Team Adversarial Hardening**:
  - `evaluation/redteam/`: 128 labeled adversarial cases across 8 vulnerability categories (out-of-scope, near-scope traps, partial evidence, direct injection, indirect injection, PII exfiltration, schema probing, resource exhaustion).
  - Achieved 95.31% pass rate, 0.0% hallucination rate on adversarial/unknown queries, and 100% citation validity.
  - `tests/test_redteam_gate.py`: CI gate verifying adversarial compliance.
- **Step E3 Graceful Failure & Robustness**:
  - `tests/test_robustness.py`: 24 unit and integration tests covering Ollama outages, circuit breaker retry (`app/llm/circuit_breaker.py`), malformed Unicode/RTL inputs, SQL injection strings, oversized payloads (413 Payload Too Large), and concurrency bounds.
- **Step E2 Deterministic Composition & In-Memory Caching**:
  - `app/core/composer.py`: Deterministic table formatting bypassing generative LLM sampling for relational SQL queries.
  - `app/core/cache.py`: Thread-safe LRU question cache and embedding cache with monotonic `data_version` invalidation.
- **Step E1 Precision@k Retrieval Tuning**:
  - Optimized hybrid BM25 + dense MiniLM fusion, achieving Precision@3 = 0.3056 and Recall@5 = 0.8056 on institutional policy texts.

### Changed
- `openapi.yaml`: Exported complete OpenAPI 3.1.0 schema with all 6 API endpoints (`/health`, `/ask`, `/feedback`, `/admin/*`).
- `docker-compose.yml`: Set `internal_net` to `internal: true`; published exclusively UI port 8501; capped total memory at 5,632 MB (5.5 GB).
- `ui/app.py`: Removed external Google Fonts `@import` in favor of native system font stacks (`-apple-system, Segoe UI, Roboto`) for 100% offline rendering.
- `app/llm/ollama_client.py`: Added strict local URL whitelist check, rejecting any non-localhost endpoints.
- `app/ingestion/embed_and_store.py`: Loads `models/all-MiniLM-L6-v2` directly from local disk with `local_files_only=True`.

---

## [0.9.0] - 2026-10-18 (Release Tag: `stage-2-mvp`)

### Added
- **Local Benchmark Evaluation Adapter & Splits**:
  - `evaluation/dataset/dev_split.json` (70%) and `evaluation/dataset/holdout_split.json` (30%) split with fixed seed.
  - `evaluation/run_eval.py`: Standardized evaluation harness scoring accuracy, grounding rate, and hallucination rate.
  - `tests/test_evaluation_gate.py`: Automated CI test enforcing quality gate thresholds.
- **Security & Conversational Isolation (Step C5)**:
  - Open vs. Strict access modes controlled via `config/settings.yaml` and `ACCESS_MODE` environment variable.
  - Role resolution derived strictly from database lookup (`users` table), never trusted to prompt text.
  - Stateless default with optional session memory enabled via `X-Session-Id` header.
- **Placement & Skill-Gap Analytics Engine**:
  - Institutional CDC placement eligibility auditing.
  - Target role skill-gap analysis with curriculum course recommendations.

---

## [0.5.0] - 2026-10-15

### Added
- Initial MVP prototype of Local Database Question-Answering System.
- FastAPI backend serving `/api/v1/health` and `/api/v1/ask`.
- Streamlit interactive chat UI with source citation badges.
- SQLite relational database with student, course, and department records.
- ChromaDB vector store with PDF document chunking and MiniLM dense embeddings.
- Ollama local client interfacing with quantized Qwen 2.5 3B and Phi-3 Mini models.
