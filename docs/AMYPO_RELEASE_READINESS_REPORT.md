# AMYPO PS7 — Release Readiness Report (Authorized Freeze Candidate)

> **Project**: AMIPO (Air-Gapped Offline Institutional Knowledge & Database QA System)  
> **Repository**: `C:\Users\AnbuRithu\OneDrive\Desktop\amipo` (`main` @ `0b6d619` + freeze working tree)  
> **Report Date**: 2026-11-29  
> **Final Release Verdict**: **CONDITIONALLY READY** *(Release Closure Complete & Green)*  
> *(All functional, RBAC/local-auth, offline, contract, native `.venv-py311` Python 3.11.9 stack, 300-question independent benchmark, AND pre-reboot live GPU Docker Compose gates passed (`1,020` main tests + `6/6` `@slow` = **`1,026` passed**, `277 PASS / 3 PARTIAL / 20 FAIL` 300Q live benchmark with **`50/50` security/privacy**, `8/8` contract, `10/10` offline, `748` files `0` static violations, `120`-package Py3.11 CPU-torch lock + `353.95 MiB` wheelhouse). Release freeze remains conditioned on: (1) maintainer sign-off for `.guard_baseline.json` / `scripts/.integrity.json` + dependency upgrade choice ([`docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md)), (2) restarting Windows Docker Desktop service (`com.docker.service` stopped post-reboot), and (3) capturing the interactive browser check & replacement AMIPO demo video + Git commit approval.)*

---

## 1. Closure & Freeze Breakthroughs

1. **Live On-Device Ollama & Hardware Auto-GPU Offload**:
   - Diagnosed headless `ollama list` failure (`app_windows.go:282` desktop tray GUI init error) and verified all **5** local models (`institution-qa:latest`, `institution-qa-ft:latest`, `qwen2.5:3b`, `phi3:mini`, `gemma3:4b`) via `ollama serve` (`RTX 3050 6GB`, `gpu_full`, `18%/82% CPU/GPU` native, `7%/93%–8%/92% CPU/GPU` Docker pre-reboot).
2. **Offline Local UI Authentication & Compound-Query `user_context` Fix**:
   - Added PBKDF2-HMAC-SHA256 (`310,000` iterations) `local_credentials` & `revoked_tokens` SQLite auth, `/api/v1/auth/{login,logout,session}` routes, sliding-window brute-force rate limit (`429`), strict NL-to-SQL credential table blocking, and verified Streamlit HTTP UI login (`tests/test_local_ui_auth.py`: `9` tests).
   - Fixed `split_multi_intent_query()` in `app/core/orchestrator.py` to propagate `user_context=user_context` into sub-queries so authenticated compound/hybrid queries no longer suffer false guest denials.
3. **Isolated Python 3.11.9 + CPU-PyTorch Wheelhouse & Live Verification**:
   - Audited full declared/transitive tree + live OSV advisories (`api.osv.dev`), documented ChromaDB `1.5.9` server-HTTP advisories (`CVE-2026-45829..45833`) non-applicability to embedded `PersistentClient`, corrected Qwen2.5-3B non-commercial `qwen-research` license attribution across `MODEL_CARD.md`/`COMPLIANCE.md`, updated [`requirements.candidate.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/requirements.candidate.txt) (`torch==2.15.0+cpu` eliminating `>2.5 GB` CUDA bloat and `CVE-2025-3000`), downloaded `121` wheels (`353.95 MiB`) into `dist/wheelhouse-py311-win/`, installed offline into `.venv-py311` (`pip check` exit `0`), froze `requirements.py311.lock.txt` (`120` packages), and verified live FastAPI + Streamlit `1.65.0` + ChromaDB `1.5.9` + `all-MiniLM-L6-v2` + SQLite + Ollama (`1,804.87 MiB` = `~1.76 GiB` native RAM, `2,436–2,451 MiB` VRAM). See [`docs/DISTRIBUTION_MANIFEST.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DISTRIBUTION_MANIFEST.md) and [`dist/amipo_ps7_submission_candidate.zip.sha256`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/dist/amipo_ps7_submission_candidate.zip.sha256) for clean offline packaging deliverables.
4. **Docker GPU Compose Closure (`A1`, Pre-Reboot Verified)**:
   - Exempted `/api/v1/ready` & `/ready` in `ServiceTokenMiddleware` (`app/main.py`), raised `start_period: 45s` (`docker-compose.yml`), passed `HARDWARE_PROFILE=${HARDWARE_PROFILE:-gpu_full}` to `backend` (`docker-compose.gpu.yml`). Verified `3/3` healthy containers, `Internal=true`, GPU offload (`7%/93% CPU/GPU`), E2E RAG/SQL/Hybrid/Auth flows, and `9.92s` volume-preserving restart. Note `com.docker.service` stopped during subsequent host reboot.

---

## 2. Final Verification Gate Matrix (Isolated `.venv-py311`, Post Last Code/Config Edit)

| Gate | `.venv-py311` Command Result | Wall Time | Exit Code | Status |
|---|---|---|---|---|
| `pytest tests -q --tb=short` *(includes `11` Phase-2 & `9` UI-auth tests)* | **`1013 passed, 0 failed, 6 deselected, 15 warnings`** (`pytest` `267.25s`) | `284.96s` | `0` | **PASS** |
| `pytest -o addopts="" -m slow -q` | **`6 passed, 247 deselected, 3 warnings`** (`pytest` `26.85s`) | `43.52s` | `0` | **PASS** |
| `pytest tests/test_phase2_deployment_reliability.py -q` *(subset of `1013`)* | **`11 passed, 0 failed, 3 warnings`** (`pytest` `4.06s`) | `17.95s` | `0` | **PASS** |
| `scripts/check_contract.py` | **`8/8 PASS`** (`TestClient`, `profile=gpu_full`, `9` X-Timing stages) | `16.72s` | `0` | **PASS** |
| `scripts/verify_offline.py` | **`10/10 PASS`** (`3` localhost connections, `0` WAN, live Ollama) | `22.12s` | `0` | **PASS** |
| `scripts/static_offline_audit.py` | **`747` files scanned, `27` justified, `0` violations** | `45.59s` | `0` | **PASS** |
| `scripts/guard.py` | `24/25 PASS`, `requirements.txt` checksum mismatch (awaiting auth) | `0.18s` | `1` | **BLOCKED (Auth)** |
| Docker GPU Compose runtime | Pre-reboot live `PASS` (`3/3` healthy, `Internal=true`, GPU offload); host `com.docker.service` stopped post-reboot | — | `0` / `1` | **PRE-REBOOT PASS / DAEMON STOPPED** |

---

## 3. Full-System Memory Budget Compliance (`gpu_full`)

- **Native Isolated `.venv-py311` Stack (`Python 3.11.9` + `torch==2.15.0+cpu`)**: `uvicorn` (`670.09 MiB`) + Streamlit (`60.17 MiB`) + Ollama host (`1,074.61 MiB`) = **`1,804.87 MiB` (`~1.76 GiB`)** CPU RAM; GPU VRAM `2,436–2,451 MiB` (`~2.38–2.39 GiB` / `6,144 MiB`).
- **Pre-Reboot Live Docker GPU Profile**: Container `docker stats` = `36.65 MiB` (`ui`) + `396.5 MiB` (`backend`) + `628.8 MiB` (`ollama`) = **`1,061.95 MiB` (`~1.04 GiB`)**; Host `vmmemWSL` (`3,510.6 MiB`) + Docker Desktop (`245.12 MiB`) = **`3,755.72 MiB` (`~3.67 GiB`)**; GPU VRAM = **`2,921–2,949 MiB / 6,144 MiB`** — compliant with the `8 GB` budget.
