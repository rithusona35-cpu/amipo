# AMIPO — Final Pre-Submission Master Checklist

> **Hackathon**: HackWithAMYPO National Hackathon 2026  
> **Problem Statement**: PS7 — Local Institutional Database Question-Answering System  
> **Release Target**: Production Freeze (`v1.0.0-rc1` / `stage-3-final`)  
> **Evaluation Date**: 2026-11-05  
> **Overall Readiness Status**: **SUBMISSION READY (WITH DEMO VIDEO PENDING RECORDING)**  

---

## 1. Nine Official Submission Deliverables Checklist

| # | Official PS7 Deliverable | Primary File Path(s) | Checksum (SHA-256) / Size | Deliverable Status | Action Required Before Submission |
| :-: | :--- | :--- | :--- | :---: | :--- |
| **1** | **Git repository with clean history** | [`.git/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo)<br>[`CHANGELOG.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/CHANGELOG.md)<br>[`.gitignore`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/.gitignore) | Head: `3bd933d`<br>Working Tree Cleanable | **PRESENT** | Stage and commit Phase 1–4 updates with conventional commit messages. |
| **2** | **README documentation** | [`README.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/README.md) | `F00886CA929CD987...`<br>18.4 KB | **PRESENT** | Verified port 8000 for backend API, 8501 for UI, offline setup steps, and sample cURL requests. |
| **3** | **Dockerfile & docker-compose.yml** | [`Dockerfile`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/Dockerfile)<br>[`docker-compose.yml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docker-compose.yml) | `B77ADA6F33176656...`<br>3.2 KB | **PRESENT** | Pinned base image `python:3.10-slim`, non-root user `10001`, `internal: true` isolation, 5.5 GB RAM limit. |
| **4** | **OpenAPI Schema & Postman** | [`openapi.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/openapi.yaml)<br>[`docs/postman_collection.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/postman_collection.json) | `4E64325E972D8360...`<br>28.6 KB (YAML) | **PRESENT** | Full OpenAPI 3.1.0 schema specifying `/api/v1/ask`, `/api/v1/health`, `/api/v1/ready` and admin endpoints. |
| **5** | **Architecture Diagram (PNG/PDF)** | [`docs/architecture_diagram.png`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture_diagram.png)<br>[`docs/architecture_diagram.pdf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture_diagram.pdf) | `569CDC1725F36ADE...`<br>777.5 KB (PNG) | **PRESENT** | High-res vector diagram depicting 5-stage guarded pipeline, deterministic composer, Ollama, and offline perimeter. |
| **6** | **Model & Technique Card** | [`docs/MODEL_CARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/MODEL_CARD.md)<br>[`models/Modelfile`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/Modelfile) | `22C8623D3169FF8F...`<br>12.8 KB | **PRESENT** | Complete architecture card: Qwen2.5-3B base, QLoRA 4-bit config, confidence scoring formula, latency profiles. |
| **7** | **Evaluation & Verification Report** | [`docs/PHASE_3_EVALUATION_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/PHASE_3_EVALUATION_REPORT.md)<br>[`docs/FINAL_SCORECARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SCORECARD.md) | Dev: 92.3% Acc<br>Red-Team: 100% Pass | **PRESENT (LOCAL)** | Audited local benchmark report over 77 Dev, 31 Holdout, and 128 Red-Team cases. Official external harness noted as unreleased. |
| **8** | **3–5 Minute Demo Video** | [`docs/DEMO_SCRIPT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DEMO_SCRIPT.md)<br>`model_demo_testing_1792670199659.webp` | Script: 4m45s<br>WebP: 7.6 MB | **ACTION REQUIRED** | Record a fresh MP4 screen recording following `docs/DEMO_SCRIPT.md` using the running UI on `http://127.0.0.1:8501`. |
| **9** | **One-Page Final Summary** | [`docs/FINAL_ONE_PAGE_SUMMARY.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_ONE_PAGE_SUMMARY.md) | 1-page condensed | **PRESENT** | High-impact executive summary summarizing system capabilities, compliance proofs, and reproduction guide. |

---

## 2. Technical Constraints & Physical Budgets Verification

- [x] **Zero Paid Third-Party Cloud APIs**: Confirmed zero calls to external APIs. Network socket audit (`scripts/verify_offline_mode.py`) confirms all traffic terminates on localhost (`127.0.0.1`).
- [x] **Strict 8.0 GB Memory Ceiling**: Operational memory peak is **1,582 MB** (1.55 GB) under full load, leaving **+6.43 GB (80.7%)** headroom.
- [x] **Fully Offline Operation**: Local embedding model (`models/all-MiniLM-L6-v2`), local ChromaDB (`vectorstore/`), local SQLite (`data/database/institution.db`), local Ollama (`qwen2.5:3b`).
- [x] **Mandatory POST `/api/v1/ask`**: Passes automated contract tests with payload `{"question": "...", "user_id": "..."}` and returns `{answer, sources, confidence}`.
- [x] **Mandatory GET `/api/v1/health`**: Returns `{"status": "ok", "model": "institution-qa", "profile": "low_ram"}` with sub-15ms response latency.
- [x] **Anti-Hallucination Grounding**: Post-hoc citation validation requires every assertion to reference verified source tokens; relational queries execute deterministically with 0.0% LLM hallucination.

---

## 3. Placement Objective Implementation Checklist

- [x] **Student Performance Tracking**: Implemented via views `v_grades`, `v_attendance`, `v_coding_challenges`, `v_project_grades`.
- [x] **Skill Proficiency Assessment**: Evaluates beginner, intermediate, advanced, expert levels using taxonomy in `config/proficiency.yaml`.
- [x] **Company Eligibility Criteria DB**: 25 recruitment rules for 4 campus recruiters stored in `v_company_criteria`.
- [x] **Student-to-Company Matching**: Three-valued logic (`PASS`, `FAIL`, `UNKNOWN`) generates granular criteria breakdown and rankings.
- [x] **Skill-Gap Recommendations**: Identifies missing skills and recommends real courses from `v_module_catalog`.
- [x] **Placement Test Suite**: 54/54 automated tests passing in `tests/test_placement_data.py`, `tests/test_placement_engine.py`, and `tests/test_criteria_engine.py`.

---

## 4. Security & Data Privacy Verification

- [x] **No Hardcoded Authentication Secrets**: `AUTH_SECRET_KEY` required from environment in production; startup terminates safely if missing or insecure.
- [x] **Local Demo Tokens Guarded**: Demo tokens restricted to explicitly enabled local demo mode (`AMIPO_ENV=development` / `ALLOW_DEMO_TOKENS=true`). Cannot activate in production.
- [x] **Role-Based Access Enforcement**: Verified student, staff, and admin permission boundaries (`tests/test_phase1_security_remediation.py`).
- [x] **Zero Student PII Exposure**: Student nominal rolls certified synthetic (`data/database/DATA_PROVENANCE.md`); all government IDs, phone numbers, addresses, and family financial data dropped at SQL view boundary.
- [x] **Adversarial & Injection Immunity**: 128/128 passed on red-team suite (0.00% prompt injection leak, 0.00% entity hallucination).

---

## 5. Verification Command Registry

To verify system integrity before judges, execute these exact standard commands:

```bash
# 1. Verify core unit & placement tests (54 tests)
pytest tests/test_placement_data.py tests/test_placement_engine.py tests/test_criteria_engine.py -q

# 2. Verify security and deployment remediation tests (24 tests)
pytest tests/test_phase1_security_remediation.py tests/test_phase2_deployment_reliability.py -q

# 3. Verify adversarial red-team safety gate (128 probes)
python evaluation/redteam/run_redteam.py

# 4. Verify 100% offline air-gapped operation (socket interception)
python scripts/verify_offline_mode.py

# 5. Start the backend service
uvicorn app.main:app --host 127.0.0.1 --port 8000

# 6. Start the user interface
streamlit run ui/app.py --server.port 8501 --server.headless true
```

---

## 6. Pre-Submission Action Checklist

Before finalizing portal submission:

- [ ] **Step 1: Record 3-5 Minute Demo Video**  
  Follow the cues in [`docs/DEMO_SCRIPT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DEMO_SCRIPT.md). Ensure the video shows live query execution, citation badges, offline network isolation, and RAM telemetry.
- [ ] **Step 2: Clean Scratch Files**  
  Ensure no temporary debug files or scratch scripts are staged in the Git repository.
- [ ] **Step 3: Commit & Tag Final State**  
  Execute `git commit` and tag the release as `v1.0.0-final`.
- [ ] **Step 4: Package Offline Tarball (Optional)**  
  If air-gapped offline submission is requested by organizers, run `python scripts/package_release.py`.

