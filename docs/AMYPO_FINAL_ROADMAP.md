# AMYPO PS7 — Final Remediation Roadmap & Status

> **Project**: AMIPO Offline Institutional QA System  
> **Baseline Audit Date**: 2026-11-25 → **Post-Verification Date**: 2026-11-26  
> **Overall Status**: **Codebase, Security, RAG, DB, Latency, Docker Config & Verification Gates Complete**

---

## 1. Completed Sprint Roadmap (Stages 1–12)

| Stage | Scope | Status | Key Verification Outcome |
|---|---|---|---|
| **Stage 1 (`SEC-01/02/03`)** | Remove forged `DIR*`/`DEAN*` admin escalation, isolate `AUTH_SECRET_KEY`/`SERVICE_TOKEN`, remove UI `demo_token_admin`/Quick-Unlock, block upcoming/leaked exam papers | **DONE** | `85 passed` across Stage 1 + all security/UI/redteam suites |
| **Stage 2 (`DB-01`)** | Exact `COUNT(*)` reporting + `>=`/`<=` precedence fix across all 5 imported nominal-roll filters & unified citation composer | **DONE** | Stage 2 + SQL/Excel/hybrid suites passing (`901` library dues, `499` lab clearances) |
| **Stage 3 (`RAG-01`)** | Backup `104.15 MB` vectorstore; exclude 5,749 nominal-roll PDF chunks -> clean `58` policy chunks; enable & fix `hybrid_search`, BM25 scoring & `2026` authority ordering | **DONE** | `135 passed` across 9 RAG/ranking/refusal/attendance suites |
| **Stage 4 (`PERF-01`)** | Eliminate `O(N^2)` scan in `entities.py`, memoize `normalize_text` (`@lru_cache`), and skip multi-word `excluded_words` in `router.py` | **DONE** | `test_ps7_intent_repair + test_router + test_entities`: `57 passed in 10.56s` (`cse` routing `10.59–16.98ms`) |
| **Stage 5 (`MIX-01`)** | Align 5 conflicting hardcoded responses in `orchestrator.py`; handle mixed `CGPA + hostel room` gracefully (`0.50` cap); dynamic DB catalog grounding in `confidence.py` | **DONE** | `4/4` Stage 5 tests passing (`9.4` + missing-room note preserved) |
| **Stage 6 (`TST-01` & Audit Fixes)** | Fix `tx-12`, `compose_spec_answer`, `HOD` CGPA leak, **Cache RBAC leak**, `composer.py:2011` bare `"fee"` regex on re-eval; align legacy assertions | **DONE** | Full 69-file suite + deployment + slow: **`1004/1004` (`0` failed), `11/11`, `6/6` live Ollama (`exit 0`)** |
| **Stage 7 (Integrity & Scripts)** | Add PyMuPDF PDF scan fallback; whitelist OOXML/negative test payloads; isolate `admin_user` HMAC in `check_contract.py`; trace `968db3bd` `requirements.txt` diff | **DONE** | `static_offline_audit.py` **`0` violations**; `guard.py` `24/25` green (awaiting auth) |
| **Stage 8 (Docker & Config)** | Harden `docker-compose.yml` (`internal: true` + `frontend_net` + `ollama/ollama:0.3.14`), align `docker-compose.gpu.yml` (`memory: 1024m`), remove `FORCE_CPU=1` from `app/main.py` & enforce `ACCESS_MODE=strict` in `.env` | **DONE** | Both `config -q` exit **`0`**; live `gpu_full` auto-selected (`RTX 3050 6GB`); Docker Desktop stopped |
| **Stages 9–11 (Live Ollama, Security & Telemetry)** | Start `ollama serve` directly; verify all 5 models + 12 strict security probes + 15-category live Ollama QA + CPU RAM / GPU VRAM budget | **DONE** | `15/15` live E2E (`0` degraded), P50 `99.17ms`, P95 `7.68s`, CPU RAM `1.73 GiB` + VRAM `2.25 GiB` |
| **Stage 12 (Final Deliverables)** | Deliver updated 10 release, technical, test, security, integrity, deployment, checklist & sanitized demo docs | **DONE** | All 10 `docs/AMYPO_*.md` deliverables verified with zero secret leaks |

---

## 2. Post-Handoff Operator & Release Actions

| Priority | Action | Commands / Reference | Why Pending / Boundary |
|---|---|---|---|
| **P1 (Container Runtime)** | Start Docker Desktop & validate live container stack (`up -d`) without pulling external images | Start Docker Desktop (`com.docker.service`), verify `docker info` & `docker image ls`, then `docker compose up -d` | `com.docker.service` is stopped on host (`npipe:////./pipe/dockerDesktopLinuxEngine` offline) |
| **P1 (Governance)** | Authorize updating `.guard_baseline.json` + `scripts/.integrity.json` for `requirements.txt` (`5b90d07a...`) & review 7-commit Git staging + `docs/SIH_DEMO_VISUAL_3MIN.mp4` | `AMYPO_INTEGRITY_INVESTIGATION.md` & `AMYPO_RELEASE_CHECKLIST.md` | Agent preserved `.guard_baseline.json`, `scripts/.integrity.json`, and Git index awaiting explicit sign-off |
| **P2 (Demo Media)** | Capture genuine 3-minute AMIPO product walkthrough video | Record live `:8501` session with `ollama serve` (`institution-qa` on `gpu_full`) | Unrelated NCCT video deletion requires explicit user confirmation |
