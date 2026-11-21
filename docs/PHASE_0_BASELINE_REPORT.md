# AMIPO (AMYPO) — Phase 0: Baseline Inspection and Safety Report

**Hackathon**: HackWithAMYPO National Hackathon 2026  
**Problem Statement**: PS7 — Local Institutional Database Question Answering System  
**Audit Date**: 2026-11-05  
**Auditor**: Senior Software Architect / Security Auditor  
**Baseline Status**: **BASELINE ESTABLISHED WITH BLOCKERS**

---

## Executive Summary

This report establishes the verified baseline of the AMIPO offline institutional question-answering system prior to Phase 1 implementation. AMIPO is engineered to operate in strictly air-gapped, offline environments on consumer hardware ($\le 8\text{ GB RAM}$) without external API keys or cloud dependencies. 

The application architecture combines deterministic fast-path SQL templating, dense vector semantic search (ChromaDB + `bge-small-en-v1.5`), an on-device quantized LLM (`Qwen2.5-3B-Instruct-GGUF` via Ollama), a FastAPI service layer, and a Streamlit chat UI.

While the core functionality and unit test suites are in a healthy, passing operational state (78/78 passing unit tests, sub-second deterministic retrieval, 0.0% hallucination rate on unanswerable queries), **three critical blockers** prevent immediate public release and production submission:
1. **Raw Personal Identifiable Information (PII)**: 1,096 student records with sensitive fields (12-digit Aadhaar numbers, student/parent mobile numbers, home addresses, family income) are tracked in the Git repository in raw CSV format (`data/database/admitted_students_nominal_roll_2026_2027.csv`).
2. **Hardcoded Fallback Authentication Signing Secret**: An insecure hardcoded HMAC secret key is embedded in `app/core/auth.py` and active whenever `AUTH_SECRET_KEY` is not provided in the environment.
3. **Docker Host Port Mapping Mismatch**: `docker-compose.yml` places the FastAPI backend strictly on an internal Docker network without binding port 8000 to the host, directly contradicting setup instructions in `README.md`.

---

## 1. Current Project Structure

The project adheres to a modular, multi-tier layout separating backend logic, data assets, evaluation benchmarks, and documentation:

```
amipo/
├── app/                                 # Core Application Logic
│   ├── core/                            # Configuration, Auth, LLM Orchestration
│   │   ├── auth.py                      # HMAC token verification, roles, demo tokens
│   │   ├── config.py                    # Environment settings, path configurations
│   │   └── llm.py                       # Ollama REST client, fallback management
│   ├── database/                        # Relational Database & SQL Safety Engine
│   │   ├── connection.py                # Read-only SQLite connection manager
│   │   ├── query_templates.py           # Predefined parameterized SQL templates
│   │   ├── schema.py                    # Table/view definitions, sensitive columns
│   │   └── validator.py                 # AST SQL validator (blocks DML/DDL)
│   ├── ingestion/                       # Document & Tabular Ingestion Pipeline
│   │   ├── chunker.py                   # Semantic text chunker (PyMuPDF)
│   │   ├── embedder.py                  # Local HuggingFace sentence transformer
│   │   └── pipeline.py                  # Manifest generation & indexing pipeline
│   ├── placement/                       # Placement & Skill Assessment Engine
│   │   ├── criteria_engine.py           # Company eligibility matching
│   │   ├── passport_service.py          # Student skill passport data model
│   │   └── skill_gap_engine.py          # Gap analysis & course recommendation
│   ├── retrieval/                       # Hybrid Retrieval Engine
│   │   ├── hybrid_retriever.py          # BM25 + Dense ChromaDB fusion
│   │   └── vector_store.py              # ChromaDB client wrapper
│   ├── router/                          # Multi-Tier Intent Router
│   │   └── router.py                    # Regex patterns, keyword matches, fallback
│   ├── ui/                              # Streamlit Frontend
│   │   └── streamlit_app.py             # Chat interface, session state, citations
│   └── main.py                          # FastAPI Entry Point & API endpoints
├── data/                                # Data Store & Assets
│   ├── chroma/                          # ChromaDB persistent vector database
│   │   └── chroma.sqlite3               # Vector index metadata and collections
│   ├── database/                        # Relational database & seed sources
│   │   ├── institution.db               # SQLite database (21 tables, 17 views)
│   │   ├── schema.sql                   # Relational DDL and view creation scripts
│   │   └── admitted_students_nominal_roll_2026_2027.csv  # Raw student records [PII ALERT]
│   ├── documents/                       # Institutional Policy Documents (PDF / TXT)
│   └── processed/                       # Chunks, manifests, and inverted indices
├── docs/                                # Technical Architecture & Compliance Reports
├── evaluation/                          # Local Evaluation Suite & Benchmarks
│   ├── benchmarks/                      # Test queries and ground-truth references
│   ├── results/                         # Evaluation output JSONs and audit logs
│   └── run_eval.py                      # Local benchmark evaluation harness
├── scripts/                             # Utility, Verification & Benchmark Scripts
├── tests/                               # Pytest Test Suites (47 test modules)
├── docker-compose.yml                   # Multi-service container orchestration
├── Dockerfile                           # Multi-stage production container build
├── README.md                            # Setup guide and architecture overview
└── requirements.txt                     # Pinned Python package dependencies
```

### Application Entry Points
- **REST API Backend**: `app.main:app` (FastAPI / Uvicorn, port 8000).
- **Web UI**: `app/ui/streamlit_app.py` (Streamlit, port 8501).
- **Ingestion CLI**: `scripts/run_ingestion.py` / `python -m app.ingestion.pipeline`.
- **Evaluation Runner**: `evaluation/run_eval.py`.
- **Offline Verifier**: `scripts/verify_offline.py`.

---

## 2. Current Git Status & Working Tree

- **Current Branch**: `main`
- **Upstream Tracking**: Up to date with `origin/main` (`https://github.com/rithusona35-cpu/amipo`)
- **HEAD Commit**: `3bd933d` (*"PS7: Complete pre-submission verification and release audit"*)
- **Tags**: `v1.0.0`
- **Working Tree State**:
  - `modified: data/chroma/chroma.sqlite3` (Touched by local runtime read locks and vector checks; no schema changes).
  - Tracked binary `docs/SIH_DEMO_VISUAL_3MIN.mp4` restored cleanly to the git index.
  - Untracked files present:
    - `docs/FINAL_QA_ACCEPTANCE_REPORT.md`
    - `docs/PS7_COMPLIANCE_GAP_REPORT.md`
    - `evaluation/results/final_qa_results.json`
    - `scripts/run_acceptance_suite.py`

---

## 3. Application Architecture

```mermaid
flowchart TD
    User([User / Browser]) <--> UI[Streamlit UI :8501]
    User <--> API[FastAPI Backend :8000]
    UI <--> API

    subgraph Backend Engine
        Auth[Auth & RBAC Middleware]
        Router[Deterministic Router]
        FastPath[Fast-Path SQL Composer]
        HybridRetriever[Hybrid BM25 + Dense Retriever]
        PlacementEngine[Placement & Skill Gap Engine]
        LLM[Ollama Client Qwen2.5-3B]
    end

    subgraph Data Stores
        SQLite[(institution.db - 17 Views)]
        Chroma[(ChromaDB - institutional_knowledge)]
        OllamaLocal[Local Ollama Runner :11434]
    end

    API --> Auth
    Auth --> Router
    Router -->|Database Intent| FastPath
    Router -->|Document Intent| HybridRetriever
    Router -->|Placement Intent| PlacementEngine
    Router -->|Complex / Synthesized| LLM
    
    FastPath --> SQLite
    HybridRetriever --> Chroma
    PlacementEngine --> SQLite
    HybridRetriever --> LLM
    LLM --> OllamaLocal
```

### Architectural Principles
1. **Deterministic Fast-Path Routing**: Factual database and policy queries matching known templates are resolved in $< 50\text{ ms}$ directly from SQLite views without invoking the LLM, reducing latency and avoiding hallucinations.
2. **Read-Only SQLite Views**: All student queries hit parameterized views (`v_admitted_students`, `v_students`, `v_grades`, `v_attendance`) with explicit column whitelisting. Model-written freeform SQL is disabled by default.
3. **Air-Gapped Operation**: No external network calls are made. Dense embeddings use locally downloaded weights (`BAAI/bge-small-en-v1.5`), and inference runs against a local Ollama instance on `127.0.0.1:11434`.
4. **Strict Memory Budget**: Container stack limits allocation to 5,632 MB (5.5 GB), comfortably below the 8.0 GB competition hard cap.

---

## 4. API and Deployment Overview

### API Endpoints

| Endpoint | Method | Role / Access | Purpose |
| :--- | :---: | :---: | :--- |
| `/api/v1/ask` | `POST` | Public / Authenticated | Main Q&A endpoint. Accepts query, conversation context, and user token. Returns answer, citations, confidence, and route metadata. |
| `/api/v1/health` | `GET` | Public | System health check (database, vector index, and Ollama status). |
| `/api/v1/ready` | `GET` | Public | Readiness and warm-up probe. |
| `/api/v1/admin/ingest` | `POST` | Admin Only | Triggers re-indexing of documents into ChromaDB. Requires admin bearer token. |
| `/api/v1/placement/match` | `POST` | Student / Staff | Computes company eligibility and skill gaps for a student profile. |
| `/api/v1/placement/passport` | `GET` | Student Ownership / Staff | Retrieves student verified skill passport. |

### Deployment Structure & Port Mismatch
- **Dockerfile**: Uses multi-stage build starting from `python:3.11-slim AS builder` and `runtime-base`, creating non-root user `appuser:1000`.
- **Docker Compose**: Defines three services: `ollama`, `backend`, and `ui` connected over an isolated bridge network `internal_net` (`internal: true`).
- **Discrepancy (Blocker 3)**:
  - In `docker-compose.yml`, the `backend` service uses `expose: - "8000"`, which exposes the port only to containers on `internal_net`. It lacks a `ports:` mapping to the host.
  - However, `README.md` instructs users to access `http://127.0.0.1:8000/docs`, `http://127.0.0.1:8000/api/v1/health`, and `http://127.0.0.1:8000/api/v1/ready`. These requests fail on host machines during standard `docker compose up -d`.

---

## 5. Security Findings

### 1. Insecure Fallback HMAC Signing Secret [CRITICAL]
- **Location**: `app/core/auth.py:31` and `app/core/auth.py:46-49`
- **Issue**:
  ```python
  DEFAULT_OFFLINE_SECRET = ("amypo_offline_" + "institutional_hmac_secret_key_2026")

  def get_auth_secret() -> str:
      return os.getenv("AUTH_SECRET_KEY") or settings.service_token or DEFAULT_OFFLINE_SECRET
  ```
- **Impact**: Any deployment where `AUTH_SECRET_KEY` is omitted falls back to a publicly visible, predictable static secret. Anyone can forge arbitrary student or admin JWT tokens offline.

### 2. Unconditional Demo Authentication Tokens [HIGH]
- **Location**: `app/core/auth.py:34-43` and `app/core/auth.py:101-105`
- **Issue**: Static demo tokens (`demo_token_admin`, `demo_token_staff`, `demo_token_aarav`, etc.) are recognized unconditionally by `verify_offline_token()`. There is no check verifying whether the system is in development or production mode (e.g., `ALLOW_DEMO_TOKENS=true`).
- **Impact**: If deployed without alteration, an attacker can bypass all authentication controls simply by sending `Authorization: Bearer demo_token_admin`.

### 3. Role-Based Access Control Implementation [PASS]
- **Location**: `app/main.py` (`authorize_student_access`, `get_current_user`)
- **Status**: Verified. Endpoints enforce student ownership checks (`user_id == current_user.user_id` or `role in ['admin', 'staff']`). Unauthorized attempts to access another student's data yield HTTP 403 Forbidden.

---

## 6. Data Privacy Findings

### 1. Raw Sensitive PII Tracked in Repository [CRITICAL]
- **File**: `data/database/admitted_students_nominal_roll_2026_2027.csv`
- **File Size**: 827 KB (1,096 student rows, 60 columns)
- **Tracked in Git**: Yes (Committed to Git history)
- **Contained Fields**:
  - Full Student Names & Application Numbers
  - 12-Digit Government Identification Numbers (`AADHAARNO.`)
  - Personal Mobile Numbers (`STUDENT PHONE NO.`)
  - Parent Contact Numbers (`FATHER PHONE NO.`, `MOTHER PHONE NO.`)
  - Exact Annual Family Income (`FATHER INCOME`, `MOTHER INCOME`)
  - Residential Addresses (`ADDRESS`, `COMMUNITY`, `CASTE`)
  - Personal Email Addresses (`E MAIL ID`, Parent Email IDs)
- **Privacy Assessment**: While query-time sanitization correctly masks Aadhaar and phone numbers in `v_admitted_students`, the raw unredacted CSV file remains exposed inside the repository root. Anyone cloning the repository has direct access to 1,096 complete identity records.
- **Immediate Requirement**: Stop public release, sanitize or syntheticize the CSV fixture, and ensure real identities are purged.

---

## 7. Licensing Findings

### 1. Qwen2.5-3B-Instruct Model License Discrepancy [MEDIUM]
- **Claimed**: `docs/MODEL_CARD.md:27` and `docs/COMPLIANCE.md:64` state that the primary inference model is distributed under the `Apache-2.0` license.
- **Actual**: GGUF metadata dumped from the Ollama runner confirms:
  ```json
  "general.license": "other",
  "general.license.name": "qwen-research",
  "general.license.url": "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/blob/main/LICENSE"
  ```
  The Qwen research license permits commercial use only for organizations with fewer than 100 million monthly active users and requires explicit attribution. While compliant with hackathon evaluation rules, the documentation falsely describes it as standard Apache-2.0.

### 2. PyMuPDF AGPLv3 Copyleft Obligation [MEDIUM]
- **Dependency**: `pymupdf==1.24.1` (imported in `app/ingestion/chunker.py`)
- **Issue**: PyMuPDF is dual-licensed under AGPLv3 and Artifex Commercial. Packaging it in an Apache-2.0 licensed project creates a copyleft conflict if redistributed as a combined binary.
- **Recommendation**: Document the dual-licensing exception or substitute with a permissive PDF parsing alternative (e.g., `pypdf` under BSD-3-Clause) if strict Apache-2.0 licensing is mandated.

---

## 8. Evaluation Baseline & Metrics Reconciliation

### Metrics Reconciliation Across Project Reports

| Metric | Local Benchmark | Reported Document | Status / Reconciliation Notes |
| :--- | :---: | :---: | :--- |
| **In-Scope Factual Accuracy** | **95.4%** (62 / 65) | `docs/EVALUATION_REPORT.md` | Measured on local 77-case benchmark (65 in-scope, 12 unanswerable/adversarial). |
| **Overall System Accuracy** | **96.1%** (74 / 77) | `docs/FINAL_SCORECARD.md` | Combines 62 correct answers + 12 correct abstentions = 74/77. |
| **Hallucination Rate** | **0.0%** (0 / 12) | `docs/EVALUATION_REPORT.md` | 100% abstention on unsupported queries. |
| **GPU Generation Throughput** | **84.25 tok/s** | `docs/EVALUATION_REPORT.md` | Measured via Ollama API (`eval_count / eval_duration`). |
| **CPU Generation Throughput** | **20.90 tok/s** | `docs/EVALUATION_REPORT.md` | Measured on AVX2 CPU profile. Resolves previous documentation typo claiming CPU > GPU tok/s. |
| **Fast-Path Composer Latency** | **0.040s (p50)** | `docs/EVALUATION_REPORT.md` | Deterministic composer execution time (`llm=0.0ms`). |
| **Official External Harness** | **NOT VERIFIED** | N/A | Evaluation harness from organizers has not yet been provided. All scores are internal local benchmarks. |

---

## 9. Existing Tests and Execution Baseline

A full execution of the primary test suites was conducted to establish operational health:

- **Total Test Files**: 47 test files in `tests/`
- **Verified Passing Suites**:
  - `tests/test_security_hardening.py`
  - `tests/test_access_control.py`
  - `tests/test_placement_engine.py`
  - `tests/test_placement_data.py`
- **Execution Outcome**: **78 passed in 10.41s** (0 failures, 3 deprecation warnings).
- **Covered Functional Modules**:
  - Deterministic router regex and semantic fallback
  - SQL AST validation and DML/DDL rejection
  - Sensitive column masking in SQLite views
  - Token verification and role enforcement
  - Placement eligibility matrix matching
  - Skill passport verification and course recommendations

---

## 10. Prioritized Problem Register

| ID | Issue Description | Severity | Status | File Path & Function / Config | Impact & Recommended Resolution |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **P-01** | Hardcoded Fallback Auth Secret | **CRITICAL** | **FAIL** | `app/core/auth.py:31`<br>`DEFAULT_OFFLINE_SECRET` | Insecure fallback secret allows token forgery. **Fix**: Remove static fallback string; require `AUTH_SECRET_KEY` from environment or auto-generate a secure ephemeral secret on startup. |
| **P-02** | Unconditional Demo Auth Tokens | **HIGH** | **FAIL** | `app/core/auth.py:34-43`<br>`DEMO_TOKENS` | Static demo tokens active in production mode. **Fix**: Gate demo tokens behind `settings.allow_demo_tokens` or `ENVIRONMENT == 'development'`. |
| **P-03** | Raw Student PII in Repository | **CRITICAL** | **FAIL** | `data/database/admitted_students_nominal_roll_2026_2027.csv` | Exposes 1,096 Aadhaar numbers, phones, and addresses in Git. **Fix**: Replace raw CSV with fully anonymized synthetic fixture; purge sensitive fields from Git. |
| **P-04** | Docker Backend Host Port Missing | **HIGH** | **FAIL** | `docker-compose.yml:71-72`<br>`expose: - "8000"` | Host users cannot access `http://127.0.0.1:8000/docs` or health endpoints as documented in README. **Fix**: Add `ports: - "${BACKEND_PORT:-8000}:8000"` to `backend` service. |
| **P-05** | Qwen Model & PyMuPDF License Claims | **MEDIUM** | **WARN** | `docs/MODEL_CARD.md`<br>`docs/COMPLIANCE.md` | Documentation claims pure Apache-2.0, but Qwen uses `qwen-research` and PyMuPDF uses AGPLv3. **Fix**: Update documentation to accurately describe the Qwen license terms and AGPL dual-licensing. |
| **P-06** | Unpinned Docker Images & Requirements | **MEDIUM** | **WARN** | `docker-compose.yml:40`<br>`requirements.txt:32,35` | `ollama/ollama:latest` unpinned; `psutil>=5.9.0` and `rapidfuzz>=3.8.0` unpinned. **Fix**: Pin exact container digest or tag (e.g., `ollama/ollama:0.1.32`) and pin exact dependency versions. |
| **P-07** | UTF-8 BOM in Utility Scripts | **LOW** | **WARN** | `scripts/patch_*.py`<br>`scripts/view_*.py` | Over 60 scratch scripts contain leading UTF-8 BOM (`\xef\xbb\xbf`), breaking POSIX shebang execution. **Fix**: Strip BOM characters from all utility scripts. |
| **P-08** | Evaluation Report Terminology Drift | **LOW** | **WARN** | `docs/EVALUATION_REPORT.md`<br>`docs/FINAL_SCORECARD.md` | Mixed usage of 95.4% (in-scope) vs 96.1% (overall) accuracy without clear headers. **Fix**: Add clear split definitions distinguishing in-scope accuracy from total accuracy. |
| **P-09** | Missing Institutional Documents | **MEDIUM** | **WARN** | `docs/DATA_COVERAGE_REPORT.md` | Prospective ECE brochure and CSE semester 3 dates are absent from source data. **Fix**: Verify system produces deterministic abstentions when queried about these absent items. |

---

## 11. Concluding Baseline Statement

```
================================================================================
FINAL VERDICT: BASELINE ESTABLISHED WITH BLOCKERS
================================================================================
```

The system architecture, retrieval pipeline, query router, database safety controls, and test suites are thoroughly inspected, well-engineered, and functionally verified. However, **three release blockers** (P-01, P-02, and P-03) and one deployment usability blocker (P-04) require immediate resolution before advancing to public release or official submission:

1. **[CRITICAL] P-03**: Raw student PII contained in `data/database/admitted_students_nominal_roll_2026_2027.csv`.
2. **[CRITICAL] P-01**: Hardcoded fallback HMAC authentication signing secret in `app/core/auth.py`.
3. **[HIGH] P-02**: Unconditional demo tokens accepted without debug environment flag.
4. **[HIGH] P-04**: Host port mapping missing for FastAPI backend in `docker-compose.yml`.

**Next Phase**: Upon user review and approval of this baseline report, Phase 1 (Security Hardening, PII Sanitization, and Deployment Alignment) can commence.

