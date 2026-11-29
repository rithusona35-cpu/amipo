# AMYPO PS7 — Final Technical Audit Report

> **System**: AMIPO (Air-Gapped Offline Institutional Knowledge & Database QA System)  
> **Repository**: `C:\Users\AnbuRithu\OneDrive\Desktop\amipo` (`main` @ `0b6d619` + post-audit repair working tree)  
> **Audit Date**: 2026-11-26  
> **Verdict**: **CONDITIONALLY READY — Live Ollama Inference, Auto-GPU, Fail-Closed `strict` Auth & Zero-Failure Tests Verified (Remaining: Docker Desktop Daemon Start & `.guard_baseline.json` Sign-Off)**

---

## 1. Executive Architecture Summary

AMIPO combines deterministic RBAC-enforced SQL analytics (`app/database/`), offline hybrid dense+lexical document retrieval (`app/retrieval/` over ChromaDB + BM25), slot/semantic query routing (`app/core/router.py`), strict post-hoc citation & numeric grounding (`app/grounding/`), and an air-gapped FastAPI + Streamlit interface (`app/main.py`, `ui/app.py`):

| Layer | Implementation | Observed Scale / State |
|---|---|---|
| **Relational Store** | `data/database/institution.db` (SQLite, read-only query views `v_*`) | `16` active seniors (`students`), `1,096` first-year admissions (`admitted_students`), `7,500` Excel nominal-roll rows (`imported_nominal_roll`, `4` audit batches in `excel_import_audit`), `22` attendance rows, `21` grades, `4` companies, `25` criteria rows, `24` schedules, `9` seeded `users`, `155` feedback rows, `18` views |
| **Vector & Lexical RAG** | `data/chroma` + BM25 index (`models/all-MiniLM-L6-v2` offline, 384-dim) | Clean `58` institutional policy chunks across `14` policy files (`5,749` nominal-roll PDF noise chunks excluded from policy RAG while keeping PDFs in `data/documents/`); `hybrid_search.enabled: true` |
| **Local LLM Client** | `app/llm/ollama_client.py` + `app/llm/circuit_breaker.py` (`institution-qa`) | Configured for `http://127.0.0.1:11434` (`low_ram` profile `num_ctx: 2048`); automatic extractive degraded fallback when daemon is unreachable |
| **Backend & UI** | FastAPI (`app/main.py`, `:8000`) + Streamlit (`ui/app.py`, `:8501`) | `py_compile` & import verified; HMAC-SHA256 `AUTH_SECRET_KEY`, `X-Service-Token` middleware, `ACCESS_MODE=identified_strict` |

---

## 2. Critical & High-Severity Defects Fixed in This Sprint

### 2.1 Security, Authentication & Access Control (`SEC-01/02/03` + Cache RBAC Fix)
1. **Forged `DIR*`/`DEAN*` Admin Escalation Removed (`app/database/query_templates.py`)**: Unrecognized `DIR*` or `DEAN*` strings previously auto-escalated to `role="admin", is_authenticated=True`; now all unrecognized IDs fail closed to `role="guest", is_authenticated=False` (seeded `DIR001` DB record preserved).
2. **`SERVICE_TOKEN` vs `AUTH_SECRET_KEY` Decoupled (`app/core/auth.py`, `app/main.py`)**: Separated signing secret from service-to-service header token, stopped treating `X-Service-Token` as user identity, switched comparisons (`DEMO_TOKENS`, `ServiceTokenMiddleware`) to `secrets.compare_digest`, rejected mismatched `X-Service-Token` alongside Bearer tokens, and permitted `Authorization: Bearer <SERVICE_TOKEN>` middleware passthrough without elevating user role.
3. **UI Admin Backdoor Removed (`ui/app.py`, `app/core/config.py`)**: Removed `"demo_token_admin"` literal bypass and `"Quick-Unlock (Demo)"` button; admin unlock requires live `200 OK` from `/api/v1/admin/ingestion-status`; `/ask` and `/feedback` attach `X-Service-Token` without spoofing admin Bearer; `.env` loads automatically outside pytest via `dotenv.load_dotenv(..., override=False)`.
4. **Cross-Identity Response Cache Leak Fixed (`app/core/orchestrator.py`)**: *Found during 10-category live API verification* — `q_cache.get/set` at 5 call sites previously keyed by `request.user_id`, which is `None` for Bearer-authenticated users and header-only callers, allowing an unauthenticated `DIR999` request to replay `student_aarav`'s cached `STU001` CGPA (`9.4`). Cache keys now bind resolved `(user_id, role, linked_student_id, is_authenticated)`.
5. **Adversarial & Privacy Guards Closed (`config/router_examples.yaml`, `app/core/router.py`, `app/core/query_spec.py`)**:
   - Blocked upcoming/confidential/leaked exam papers and question banks (`CAT12_ADV_03`) at Phase A (`UNSUPPORTED_QUERY`).
   - Added `Head of ... Department` / `HOD` to unsupported `faculty` entity routing (`router.py:1156`), closing a P0 bug that leaked student CGPA on department leadership questions.
   - Closed anonymous row-level data exposure under `ACCESS_MODE=strict` (`query_spec.py:1098`) and prevented `guest`/`student` from probing non-existent student IDs (`orchestrator.py:1496`).
6. **PDF Prompt-Injection Scan Fallback (`app/api/admin.py`)**: Added `pymupdf` (`fitz`) fallback when `pypdf` is not installed so uploaded PDF instruction-pattern security scanning executes reliably instead of silently skipping on `ImportError`.

### 2.2 Database Totals, Excel Nominal Roll & Truthfulness (`DB-01`, `MIX-01`)
1. **Exact `COUNT(*)` Alongside `LIMIT 50` Previews (`app/database/query_templates.py`, `app/core/composer.py`)**: Added `_run_counted_nominal_filter()` and unified composer formatting for all 5 imported nominal-roll filter templates (`cgpa_filter`, `attendance_filter`, `library_dues`, `lab_clearance`, `placement_eligibility`), fixing `>=`/`<=` precedence and surfacing exact matches (`901` library dues, `499` lab clearances) with verbatim aggregate citations passing `check_sources_coverage`.
2. **QuerySpec Routing & Incomplete-Cohort Truthfulness (`app/core/query_spec.py`)**: Fixed `is_strength_query` group-by carving so `tx-12` (`compare_and_identify`) and Pandas Oracle `QUESTIONS_GROUP_BY` both route accurately; handled `count_total` inside `compose_spec_answer()` so `"How many students are in the college?"` discloses `16` seniors + `1,096` first-year admissions separately without rendering `None` or unconfirmed `1112`.
3. **Mixed Partial Queries & Dynamic Catalog (`app/core/composer.py`, `app/grounding/confidence.py`, `app/core/orchestrator.py`)**: Registered hostel room number in `UNAVAILABLE_ATTRIBUTES` with `0.50` `partial_support` confidence cap so `CAT14_DEG_02` preserves verified `9.4` CGPA while flagging missing room data; aligned all 5 hardcoded ambiguity/strength strings with indexed docs; switched `check_entity_catalog_grounding()` to dynamic DB vocabulary (`STU_YYYY_#####` + 8,612 records).

### 2.3 Hybrid RAG & Latency Optimization (`RAG-01`, `PERF-01`)
1. **Clean 58-Chunk Policy Vectorstore**: Backed up `104.15 MB` pre-cleanup `data/chroma` + `data/processed`, excluded `*nominal*roll*` PDFs from policy ingestion (`is_excluded_from_policy_rag()`) while retaining the PDFs untouched in `data/documents/`, reset `window_expansion` cache on rebuild, and rebuilt `58` policy chunks (`errors=[]`).
2. **Hybrid Scoring & Authority Ordering (`app/retrieval/hybrid.py`, `app/core/orchestrator.py`, `config/settings.yaml`, `config/abbreviations.yaml`)**: Exposed & enabled `hybrid_search.enabled: true`, fixed BM25-only exact-code penalty (`term_overlap >= 0.50`), fixed `max_c_score < 0.48` paraphrase refusal bug, restored `order_chunks_by_authority_and_recency()` (`2026` attendance policy > `2024`), and kept `ctc: "ctc"` so `12.0` LPA (`placement_policy_p1_c2`) retrieves directly.
3. **Cold-Start & Entity Resolution Speedups (`app/core/entities.py`, `app/core/router.py`)**: Replaced `O(N^2)` `_register_candidate()` scan with `O(1)` set check (`~4.0s -> ~0.20s` load), added `@lru_cache(maxsize=32768)` + short-token pre-filter in `EntityRegistry.resolve()`, and added multi-word `excluded_words` checks in `router.py:155-162,211-218` so normalized department expansions like `"Computer Science"` do not scan all `8,612` student records (dropping `"When is last date of semester 3 for cse"` from `107–120ms` to `10.59–16.98ms`).

---

## 3. Infrastructure, Dependencies, Integrity & Script Hygiene Audit

| Domain | Audit Finding | Resolution / Current Status |
|---|---|---|
| **Offline Static Audit (`scripts/static_offline_audit.py`)** | Initially flagged 9 false positives (`schemas.openxmlformats.org` in `excel_importer.py`, negative test URLs in `test_excel_ingestion_and_queries.py` & `test_ollama_integration.py`) | Whitelisted ECMA-376 OOXML namespaces and negative security test strings; **`745` files scanned -> `27` justified, `0` violations (`exit 0`)** |
| **Integrity Guard (`scripts/guard.py` & `.guard_baseline.json`)** | `24/25` protected baseline files PASS; `requirements.txt` reports checksum mismatch (`expected 33eaf6eaf302c52ec59c4302c7375a988793612a9d923f6567908630d9e3dcc1`, `actual 5b90d07a3f84ded07ea1679ff8485c93a49a0c3cdbedb65c06205ae055051a52`) | Forensically traced via Git blob history + raw LF/CRLF SHA-256: Nov 22 commit `968db3bd` added `python-multipart==0.0.9` and pinned `psutil==5.9.8` & `rapidfuzz==3.8.1`, without updating `.guard_baseline.json` or `scripts/.integrity.json`. `scripts/guard.py` supports `--quiet` only (no `--init` flag); baseline left untouched pending explicit maintainer authorization |
| **Host Python Dependencies & Runtime Skew** | Host runs `Python 3.10.8` (`pip 26.2.1`) while `Dockerfile` uses `python:3.11.8-slim`; `python -m pip check` exits `1` due to host `tensorflow 2.21.0` (`protobuf<8.0.0,>=6.31.1`) vs `protobuf 5.29.6`; `pypdf` absent (`PyMuPDF`/`fitz` used) | `tensorflow` is outside `requirements.txt`; `excel_importer.py` supports `openpyxl` + stdlib XML fallback; `admin.py` falls back cleanly to `fitz`. Clean `python:3.11.8-slim` container build resolves host env skew |
| **`scripts/` Repository Inventory & Contract Helper** | `192` files in `scripts/` (`126` AMIPO + `66` external NCCT/BOM helper scripts); `check_contract.py` failed HTTP 401 once `.env` activated `SERVICE_TOKEN` | Preserved external scripts cleanly without destructive deletion; updated `scripts/check_contract.py:_post` to attach `settings.service_token` in `X-Service-Token` (`8/8 PASS`, `exit 0`) |
| **Docker Compose (`docker-compose.yml`, `docker-compose.gpu.yml`)** | Base needed `internal: true` + Compose v2 `version` cleanup; GPU overlay (`docker-compose.gpu.yml`) also had `version: '3.8'` and failed `config -q` due to `mem_reservation` vs `deploy.resources.reservations.memory` mismatch; host Docker Desktop daemon stopped | Enforced **`internal: true` on `internal_net`** + **`frontend_net`** bridge, retained **`ollama/ollama:0.3.14`**, removed `version: '3.8'` from both files, set `memory: 1024m` in GPU overlay (`base config -q` & `gpu config -q` both exit `0`; `test_docker_compose_configuration` PASS) |

---

## 4. Documented Limitations & Operational Boundaries

1. **Live On-Device Ollama Running (`ollama serve`) vs. Stopped Docker Desktop (`com.docker.service`)**: Running `ollama serve` directly avoids the Windows tray GUI COM error (`app_windows.go:282`) and serves all 5 local models (`institution-qa`, `institution-qa-ft`, `qwen2.5:3b`, `phi3:mini`, `gemma3:4b`) with auto-selected `gpu_full` (`RTX 3050 6GB`, `18%/82% CPU/GPU`). Host Docker Desktop (`npipe:////./pipe/dockerDesktopLinuxEngine`) remains `Stopped`, gating live container runtime verification until launched interactively.
2. **Production `.env` (`ACCESS_MODE=strict`) & Isolated Evaluator Compatibility**: Workspace `.env` enforces `APP_ENV=production`, `ACCESS_MODE=strict`, `ALLOW_DEMO_TOKENS=false`, `ENABLE_ADMIN=false`, and distinct 64-hex `AUTH_SECRET_KEY`/`SERVICE_TOKEN`. Possession of `SERVICE_TOKEN` without an authenticated user HMAC token fails closed (`ACCESS_DENIED`), while `pytest` remains isolated via `config.py` (`identified_strict`) and `scripts/check_contract.py` Check 7 authenticates explicitly via an isolated `admin_user` HMAC token. `ui/app.py` Guest explicitly sends `"guest_user"` rather than `None`.
3. **Demo Identity Model vs Production IdP**: `ui/app.py` provides a demo role switcher + server-side `SERVICE_TOKEN` unlock flow verified against `/api/v1/admin/ingestion-status`; this is suitable for offline evaluation/hackathon demonstration, not enterprise SSO/OIDC multi-tenant production without an external IdP.
4. **Integrity Baseline & Deleted NCCT Asset**: `.guard_baseline.json` and `scripts/.integrity.json` remain at original `6d30c996` checksums awaiting explicit user authorization to update for `requirements.txt` (`968db3bd`). `docs/SIH_DEMO_VISUAL_3MIN.mp4` belonged to NCCT/SIH26087 per `docs/VIDEO_RECORDING_REPORT.md` and should remain deleted until replaced by an authentic AMIPO recording.
