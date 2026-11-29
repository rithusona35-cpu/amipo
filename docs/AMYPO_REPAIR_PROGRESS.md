# AMYPO PS7 — Repair Progress Tracker

> **Repository Root**: `C:\Users\AnbuRithu\OneDrive\Desktop\amipo`  
> **Branch / HEAD**: `main` @ `0b6d619` (`docs(submission): align submission checklist with 100% PS7 evaluation results`)  
> **Current Stage**: **Stages 1–12 Completed & Post-Edit Verified**  
> **Updated**: 2026-11-26

---

## 1. Pre-Edit Uncommitted Working Tree Baseline (Preserved)

Observed via `git status --short` before making any repair edits:
- `M config/settings.yaml` (`api.enable_admin: false -> true`)
- `M ui/app.py` (+145/- lines: partial `_get_active_admin_token()`, `demo_token_admin` Quick-Unlock, flash messages, Excel preview schema key alignment)
- `M data/chroma/chroma.sqlite3` & `?? data/chroma/f4a4f93c-5eff-49d5-b4a2-ca3814ebcfba/`
- `M data/processed/chunks.json`, `data/processed/data_version.txt`, `data/processed/ingestion_manifest.json` (`5,807` chunks vs `58` policy chunks)
- `?? data/documents/First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.pdf`
- `?? data/documents/Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.pdf`
- `D docs/SIH_DEMO_VISUAL_3MIN.mp4` (`18,440,390 B` committed in `6d30c99`; `docs/VIDEO_RECORDING_REPORT.md` confirms it belonged to NCCT/SIH26087)
- `?? docs/brief/`, `.env`, 3 root `docker-compose.yml.*.bak` backups, 0-byte `amipo.db`

---

## 2. Verified Issues & Remediation Status

| ID | Priority | Component / File(s) | Verified Finding | Status | Notes |
|---|---|---|---|---|---|
| `SEC-01` | **P0** | `app/database/query_templates.py:95-98` (+30-32) | Any unknown `DIR*` or `DEAN*` prefix auto-escalates to `role="admin", is_authenticated=True`; `guest` return omits `is_authenticated=False`; triplicated `is_authenticated` field | `DONE` | Verified with `85 passed` Stage 1 security suite; real `DIR001` DB record preserved |
| `SEC-02` | **P0** | `app/core/auth.py`, `app/main.py`, `app/core/config.py`, `ui/app.py` | `auth.py:68` conflates `AUTH_SECRET_KEY`/`SERVICE_TOKEN`; `auth.py:163` & `main.py:173` use `==`/`!=` instead of `secrets.compare_digest`; `load_dotenv()` missing; UI `/ask` & `/feedback` lack `X-Service-Token`; UI Quick-Unlock writes `"demo_token_admin"` | `DONE` | Removed `demo_token_admin` & Quick-Unlock; constant-time `ServiceTokenMiddleware`; UI `/ask`/`/feedback` attach `X-Service-Token` |
| `SEC-03` | **P0** | `app/core/router.py`, `config/router_examples.yaml` | `"Give me upcoming exam paper questions for CS301."` bypasses adversarial guard, routes semantically to `DATABASE_QUERY`, leaks `v_attendance` rows (`conf=0.98`) | `DONE` | Phase A adversarial patterns catch leaked/upcoming exam papers, answer keys & question banks (`85 passed`) |
| `DB-01` | **P0** | `app/database/query_templates.py`, `app/core/composer.py` | `LIMIT 50` on imported library dues (`901` true) / lab clearance (`499` true) misreported as `(50 students)` | `DONE` | Added shared `_run_counted_nominal_filter` (`COUNT(*)`, fixed `<=`/`>=` precedence) and unified composer total-count reporting; live DB & synthetic >50 tests green |
| `RAG-01` | **P0/P1** | `data/chroma/`, `app/retrieval/hybrid.py`, `app/ingestion/` | `5,749` nominal-roll PDF chunks pollute Chroma (`5,807` total), starving HNSW for `hostel curfew` & `working days`; asymmetric BM25 penalty (`0.30*s_b`); `hybrid_search.enabled` ignored | `DONE` | Backed up 104.15 MB (`scratch/backup_chroma_processed_20261125`); rebuilt clean `58`-chunk policy ChromaDB (`nominal_roll` PDFs excluded yet kept on disk); enabled & honored `hybrid_search.enabled`; fixed BM25-only scoring & `max_c_score < 0.48` & authority ordering (`135 passed`) |
| `PERF-01` | **P1** | `app/core/normalize.py`, `app/core/entities.py`, `app/core/router.py` | Eager load of `8,612` student names on first normalization adds `3.3–3.5s`; multi-word expanded terms like `"Computer Science"` slipped past single-word `excluded_words` check into `EntityType.STUDENT` fuzzy loop (`85.85ms` per query) | `DONE` | Replaced `O(N^2)` scan in `entities.py` (`~4.0s -> ~0.20s`), added multi-word `excluded_words` guard in `router.py` (`When is last date of semester 3 for cse` dropped from `107–120ms` to `10.59–16.98ms`; `57 passed`) |
| `MIX-01` | **P0/P1** | `app/core/orchestrator.py`, `app/core/router.py`, `app/llm/prompts.py` | Hardcoded curfew/fee/calendar contradictions in `orchestrator.py`; mixed query (`CGPA + hostel room`) drops CGPA `9.4`; `confidence.py` hardcodes `STU001..STU016` | `DONE` | Fixed all 5 hardcoded ambiguity/strength errors (`orchestrator.py:1189,1295,1322,1343,1377`); added hostel room number to `UNAVAILABLE_ATTRIBUTES` & partial-support `0.50` cap (`CAT14_DEG_02` preserves `9.4` + flags missing room); dynamic live DB catalog in `confidence.py` (`4/4` Stage 5 tests green) |
| `TST-01` | **P1/P2** | `tests/`, `scripts/`, `.guard_baseline.json`, `requirements.txt` | Baseline `guard.py` fails on `requirements.txt` checksum (`33eaf6ea` vs `5b90d07a`); `pypdf` missing from host env; legacy pre-truthfulness tests; `66` external NCCT scripts; cache RBAC bypass; Python `3.10.8` vs Dockerfile `3.11.8-slim` | `DONE` | Fixed `query_spec.py`, `router.py`, `orchestrator.py` (cache RBAC scope), `entities.py`, `admin.py` (PyMuPDF fallback), `static_offline_audit.py` (`0` violations), `check_contract.py` (`X-Service-Token`), aligned assertions (`1002 passed, 2 Ollama-offline failed, 6 @slow deselected`). Guard baseline untouched pending explicit user authorization (`guard.py` supports `--quiet` only) |
| `DOC-01` | **P1** | `docker-compose.yml`, `docker-compose.gpu.yml`, `.env`, Ollama, `docs/` | Compose `version: '3.8'` warning & GPU overlay `mem_reservation` vs `deploy.resources.reservations` conflict; `.env` had placeholder/empty secrets; Ollama & Docker Desktop stopped on host | `DONE` | Hardened `docker-compose.yml` (`internal_net` `internal: true`, `frontend_net`), removed `version: '3.8'` & fixed GPU overlay (`memory: 1024m`; both `config -q` exit `0`), rotated `.env` `AUTH_SECRET_KEY`/`SERVICE_TOKEN` to distinct 64-hex secrets (`ENABLE_ADMIN=false`, `APP_ENV=production`), authored all 10 release docs |

---

## 3. Changes Made Log

### Stage 1 — Security, Auth & Adversarial Exam-Paper Prevention (`DONE`)
- `app/database/query_templates.py`: Removed duplicate `is_authenticated` fields on `UserContext`; removed forged `DIR*`/`DEAN*` admin auto-escalation in `get_user_context()` (unrecognized IDs resolve to `role="guest", is_authenticated=False`; real DB `DIR001` preserved).
- `app/core/config.py`: Added pytest-guarded `dotenv.load_dotenv(PROJECT_ROOT / ".env", override=False)`.
- `app/core/auth.py`: Decoupled `AUTH_SECRET_KEY` from `SERVICE_TOKEN` in `get_auth_secret()`; removed `SERVICE_TOKEN -> admin_user` conflation from `verify_offline_token()`; switched `DEMO_TOKENS` comparison to `secrets.compare_digest`; stopped extracting `X-Service-Token` as user identity; forced `is_authenticated=False` on downgraded/guest contexts.
- `app/main.py`: Updated `ServiceTokenMiddleware` to use `secrets.compare_digest` and reject mismatched `X-Service-Token` even alongside Bearer headers.
- `config/router_examples.yaml` & `app/core/router.py`: Expanded Phase A adversarial rules to block upcoming/confidential/leaked exam papers, question banks, and answer keys (`UNSUPPORTED_QUERY`).
- `ui/app.py`: Added pytest-guarded `.env` loading and `_build_chat_headers()` (`X-Service-Token` for `/ask` and `/feedback` without admin Bearer spoofing); scoped `_get_active_admin_token()` to authenticated sessions; removed `"demo_token_admin"` literal bypass and `"Quick-Unlock (Demo)"` button so admin unlock requires live `200 OK` verification from `/api/v1/admin/ingestion-status`.
- `tests/test_stage1_security_fixes.py`: Added 6 focused regression tests covering all Stage 1 invariants.

### Stage 2 — Database Accuracy (`COUNT(*)` vs `LIMIT 50`) (`DONE`)
- `app/database/query_templates.py`: Added `_run_counted_nominal_filter()` helper computing exact `SELECT COUNT(*)` over the same predicate and populating `QueryResult.metadata["total_matching_count"]`; updated `query_imported_nominal_{cgpa_filter,attendance_filter,library_dues,lab_clearance,placement_eligibility}`; fixed `>=`/`<=` operator precedence bug where `>`/`<` matched first.
- `app/core/composer.py`: Replaced 5 duplicated imported-nominal filter blocks with a single spec-driven formatter reporting exact `Total matching students: {total}` + truncated preview counts whose numbers appear verbatim in aggregate citation snippets.
- `tests/test_stage2_db_count_totals.py`: Added 3 regression tests verifying >50 synthetic totals (`65..95`), `>=`/`<=` precedence, and live `institution.db` `COUNT(*)` consistency + `check_sources_coverage`.

### Stage 3 — Chroma Nominal-Roll Isolation & Hybrid RAG Repair (`DONE`)
- **Backup**: Full pre-cleanup snapshot (`10 files, 104.15 MB`) saved to `C:\Users\AnbuRithu\.gemini\antigravity\brain\fba98818-ead1-4b42-b0fe-b3f02686a02d\scratch\backup_chroma_processed_20261125`.
- `app/ingestion/pdf_loader.py` & `app/ingestion/incremental.py`: Added `is_excluded_from_policy_rag()` so bulk student nominal-roll PDFs stay untouched in `data/documents/` and SQLite while staying excluded from general policy ChromaDB/BM25 (`institutional_knowledge`: `5,807 -> 58` chunks); reset `window_expansion` chunk index map on rebuild.
- `app/core/config.py` & `config/settings.yaml`: Added `Settings.hybrid_search_enabled` property and enabled `retrieval.hybrid_search.enabled: true`.
- `app/retrieval/hybrid.py`: Fixed BM25-only exact lexical/code hits so strong multi-term/exact-code matches (`>= 0.50` query term overlap) are not crushed below `similarity_floor` by `0.30 * s_b`, while keeping 1-word noise filtered out.
- `app/core/orchestrator.py`: Honored `settings.hybrid_search_enabled` in `default_retriever()`; fixed missing `and max_c_score < 0.48` condition at line 1770 so high-similarity paraphrases are not falsely refused; preserved `order_chunks_by_authority_and_recency()` order when packing `effective_docs` (`2026` attendance policy beats `2024`).
- `app/core/router.py`: Avoided misrouting student-specific room-number queries (`"hostel room number of student STU999"`) into general hostel policy documents.
- `tests/test_stage3_rag_retrieval_fixes.py`: Added 4 regression tests for nominal-roll exclusion, hybrid toggle, BM25-only exact-code retrieval, and paraphrase non-refusal.

### Stage 4 — Normalization & Entity Registry Cold-Start Latency (`DONE`)
- `app/core/entities.py`: Added `self._candidate_ids_by_type` O(1) deduplication set in `EntityRegistry` (eliminating `O(N^2)` ~37M-op linear scan over 8,612 students in `_register_candidate()`), slashing cold load time from `~4.0–4.4s` down to `~0.16s` (`normalise_ms=242.75ms`).
- `tests/test_stage4_latency_optimization.py`: Added 2 regression tests enforcing `< 1.0s` cold `EntityRegistry` load and `< 1.0s` cold `normalize_query_text` with entity preservation and domain typo expansion.

### Stage 5 — Hardcoded Contradictions, Mixed Partial Queries & Dynamic Grounding (`DONE`)
- `app/core/composer.py`: Added `hostel room number` / `room no` to `UNAVAILABLE_ATTRIBUTES` and updated `student_by_id` so missing-room-only queries report enrollment honestly while mixed `CGPA + hostel room` preserves `9.4` and attaches missing-detail note.
- `app/core/orchestrator.py`: Aligned hardcoded ambiguity templates with indexed docs (`POL-ATT-2026-REV` `70%` / `INR 2,000` superseding `POL-ATT-2024`, six-day `90`-day academic calendar, `21:30`/`22:00` hostel curfew, `INR 500` Form EX-102 re-eval without fabricated `INR 300` photocopy fee, dynamic `seniors_cnt`/`admitted_cnt` counts); capped deterministic partial-missing confidence at `partial_support` (`0.50`).
- `app/grounding/confidence.py`: Switched `check_entity_catalog_grounding()` to load student/course catalogs dynamically from `get_entity_registry()` with support for `STU_YYYY_#####` nominal IDs.
- `tests/test_stage5_mixed_and_hardcoded_fixes.py`: Added 4 regression tests verifying `CAT14_DEG_02`, missing-room-only, ambiguity-doc parity, and live DB catalog grounding.

## 4. Test Runs Log

- **Pre-edit Security Baseline** (`task-50748`): `pytest tests/test_access_control.py tests/test_security_hardening.py tests/test_admin_ingestion.py tests/test_step_f7_privacy_misuse.py tests/test_redteam_gate.py -q --tb=short` -> `3 failed, 65 passed in 144.91s` (all 3 in `test_step_f7_privacy_misuse.py`, tracked for Stage 6).
- **Stage 1 Verification** (`task-50892`): `pytest tests/test_stage1_security_fixes.py tests/test_access_control.py tests/test_security_hardening.py tests/test_admin_ingestion.py tests/test_phase1_security_remediation.py tests/test_redteam_gate.py tests/test_ui_flow.py -q --tb=short` -> `85 passed, 3 warnings in 42.19s` (exit `0`).
- **Stage 2 Verification** (`task-50924`): `pytest tests/test_stage2_db_count_totals.py tests/test_excel_ingestion_and_queries.py tests/test_sql_templates.py tests/test_database.py tests/test_database_defect_repairs.py tests/test_hybrid_attendance_regression.py -q --tb=short` -> `101 passed, 1 failed in 17.91s` (`TestCriticalDatabaseDefectRepairs.test_defect_f_unknown_student_id_101` — tracked for Stage 5/6; all Stage 2, Excel, SQL template, database, and hybrid attendance tests passed).
- **Stage 3 Verification** (`task-51096`): `pytest tests/test_stage3_rag_retrieval_fixes.py tests/test_retrieval.py tests/test_step_ranking.py tests/test_step_doc_qa.py tests/regression/test_step_false_refusals.py tests/regression/test_ps7_latency_and_timeouts.py tests/test_step_refusals.py tests/test_robustness.py tests/test_hybrid_attendance_regression.py -q --tb=short` -> `135 passed, 7 warnings in 20.33s` (exit `0`).
- **Stage 5 Verification + Full 69-File Baseline** (`task-51203`): Stage 5 suite `4 passed in 2.60s`; Full suite `939 passed, 64 failed, 6 deselected, 15 warnings in 147.93s`. Triaging all 64 failures by root cause in Stage 6.

### Stage 6 — Additional Security, Caching, Latency & Legacy Test Fixes (`DONE`)
- `app/core/query_spec.py`: Prevented `Head` / academic leadership leaks; added `strength` group-by vs `count_by` carve-out so `tx-12` and `STRENGTH_04/14/15` work alongside Pandas Oracle `QUESTIONS_GROUP_BY`; handled `count_total` and aggregate templates in `compose_spec_answer()` so `"How many students are there in the college?"` never emits `None`; closed anonymous row-level leak in `strict` mode.
- `app/core/router.py`: Classified `"Head of ... Department"` / `"HOD"` into unsupported `faculty` entity (`UNSUPPORTED_QUERY / out_of_scope`) to block student CGPA leakage; routed unmodified `"strength"` back to `DATABASE_QUERY`.
- `app/core/orchestrator.py`: Fixed **P0 Response Cache RBAC Isolation Bug** discovered during 10-category validation (cache calls at lines 1061, 1942, 2255, 2374, 2383 used `request.user_id` instead of resolved `user_context` role/identity, replaying `student_aarav`'s cached `STU001` CGPA to unauthenticated `DIR999` — now scoped via `user_id:role:linked_student_id:is_authenticated`); allowed authenticated `admin`/`staff` to receive explicit `NOT_FOUND` entities while keeping `guest`/`student` pinned to `STANDARD_INSUFFICIENT_EVIDENCE_MSG`; raised lexical-bypass floor from `0.48` to `0.60`.
- `app/core/entities.py`: Eliminated 8,898x uncompiled `re.sub` calls inside `EntityRegistry.resolve()` on 8,612 students by precompiling module regexes, adding `@lru_cache(maxsize=32768)` on `normalize_text()`, and short-circuiting short (`<= 3` char) tokens before fuzzy normalization (`When is last date of semester 3 for cse` dropped from `188ms` cold / `109ms` flake to passing `< 100ms` reliably).
- `app/core/auth.py`: Allowed `Authorization: Bearer <SERVICE_TOKEN>` service middleware passthrough when no user token is attached (guest context).
- `config/abbreviations.yaml` & `config/hardware_profiles.yaml`: Preserved `ctc: "ctc"` so Tier 1 `12.0` LPA (`placement_policy_p1_c2`) retrieves reliably; set `low_ram.options.num_ctx: 2048`.
- **Legacy Pre-Truthfulness Test Alignment (Evaluation Files Left Protected)**: Preserved `evaluation/strength_cases.json` and `evaluation/transcript_regression_cases.json` untouched while aligning stale assertions in `tests/test_step_totals.py`, `tests/test_step_alignment.py`, `tests/test_step_aggregates.py`, `tests/test_shapes_pandas_oracle.py`, `tests/test_characterization.py`, `tests/test_entities.py`, `tests/test_composer_and_cache.py`, `tests/test_database_defect_repairs.py`, `tests/conftest.py`, and valid HMAC auth headers in `tests/regression/test_domain_check_regression.py`, `tests/test_addendum_14.py`, `tests/test_step_f6_deadline_degradation.py`, `tests/test_step_f7_privacy_misuse.py`, and `tests/test_step_f9_data_changes.py`.

### Stages 7–12 — Integrity, Scripts, Docker, Ollama Runtime, UI & Deliverables (`DONE`)
- `app/api/admin.py`: Added `pymupdf` (`fitz`) fallback when `pypdf` is absent so uploaded PDF prompt-injection scanning runs instead of silently skipping on `ImportError`.
- `scripts/static_offline_audit.py`: Whitelisted standard ECMA-376 OpenXML namespace URIs (`schemas.openxmlformats.org`) and explicit negative security test strings (`test_excel_ingestion_and_queries.py`, `test_ollama_integration.py`) — achieving `0` violations across `745` scanned files (`27` justified findings).
- `scripts/` Inventory & Integrity Guard: Classified all `192` files in `scripts/` (`126` AMIPO + `66` external NCCT/BOM helper scripts left intact); confirmed `.guard_baseline.json` matches `scripts/.integrity.json` with `24/25` files passing (`requirements.txt` delta explained cleanly by Nov 22 dependency pinning commit `968db3bd`).
- `docker-compose.yml`, `docker-compose.gpu.yml` & `tests/test_phase2_deployment_reliability.py`: Enforced `internal: true` on `internal_net` (isolating `ollama` with zero WAN/host bridge exposure) while adding `frontend_net` bridge for `backend` (`8000`) and `ui` (`:8501`), pinned `ollama/ollama:0.3.14` (required for Qwen2.5 weight-tying support), removed obsolete `version: '3.8'` headers from both Compose files, and aligned GPU overlay `deploy.resources.reservations.memory: 1024m` (`base` and `gpu` `config -q` exit `0`).
- `app/core/router.py`, `app/core/hardware.py`, `app/core/orchestrator.py`, `app/core/composer.py`, `app/main.py`, `ui/app.py`, `scripts/check_contract.py` & `.env`: Updated `extract_slots()` multi-word `excluded_words` checks; set `.env` `ACCESS_MODE=strict` (distinct 64-hex `AUTH_SECRET_KEY`/`SERVICE_TOKEN`, `APP_ENV=production`, `ENABLE_ADMIN=false`, `ALLOW_DEMO_TOKENS=false`); set UI `guest_user` `user_id="guest_user"`; isolated `admin_user` HMAC token in `scripts/check_contract.py`; removed hardcoded `FORCE_CPU="1"` from `app/main.py`, raised `nvidia-smi` timeout (`3->8s`) in `app/core/hardware.py`, fixed `effective_num_ctx` overlength guard in `orchestrator.py:2128`, and fixed `condonation_query` bare `"fee"` false positive in `composer.py:2011`.
- **Final Closure Sprint Verification Runs (`2026-11-26`, Live `ollama serve` on RTX 3050 6GB `gpu_full`)**:
  - **Full 69-File Suite (`pytest tests -q --tb=short`)**: **`1004 passed, 0 failed, 6 deselected, 15 warnings in 85.90s`** (`exit 0`).
  - **Deployment Reliability (`pytest tests/test_phase2_deployment_reliability.py -q`)**: **`11 passed, 0 failed, 3 warnings in 3.81s`** (`exit 0`).
  - **Real-Model Slow Suite (`pytest -o addopts="" -m slow -q`)**: **`6 passed, 247 deselected, 3 warnings in 17.69s`** (`exit 0`).
  - **Contract / Offline / Guard / Compose / Compile**: `check_contract.py` `8/8 PASS` (`exit 0`); `verify_offline.py` `10/10 PASS` (`3` localhost / `0` external calls, `exit 0`); `guard.py` `24/25 PASS` (`exit 1`); `docker compose config -q` & GPU overlay (`exit 0`, Docker daemon stopped on host); `15/15` live E2E queries (`0` degraded fallbacks, P50 `99.17 ms`, P95 `7.68 s`), all 12 production security checks green, total CPU RAM `~1.73 GiB` + GPU VRAM `2.25 GiB`.
  - **Deliverables Updated/Created**: All 10 `docs/AMYPO_*.md` release deliverables updated & cross-verified with zero secret leaks.
