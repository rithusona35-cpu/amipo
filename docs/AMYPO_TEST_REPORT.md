# AMYPO PS7 — Verified Test & Validation Report (Authorized Py3.11 & Release Freeze)

> **Executed After Final Code Edit**: 2026-11-27 (Isolated **`.venv-py311`** `Python 3.11.9` + live GPU Docker Compose pre-reboot telemetry)  
> **Runners**: Isolated `.venv-py311` (`Python 3.11.9`, `pip check` `exit 0`, `torch==2.15.0+cpu`, `chromadb==1.5.9`, `streamlit==1.65.0`, `fastapi==0.138.1`) + temporary `ollama serve` (`RTX 3050 6GB`, `18%/82% CPU/GPU`) + `.env` (`APP_ENV=production`, `ACCESS_MODE=strict`, `ENABLE_ADMIN=false`, `ALLOW_DEMO_TOKENS=false`). Pre-reboot live Docker Compose stack (`local_qa_ollama`, `local_qa_backend`, `local_qa_ui`) verified `3/3` healthy (currently `com.docker.service` stopped after host reboot).

---

## 1. Master Closure Verification Table (Execution 6 — Isolated `.venv-py311`)

| Verification Command (`.venv-py311\Scripts\python.exe`) | Host `py -3.10` Baseline | Latest Isolated `.venv-py311` Result (This Freeze Gate) | Wall Time | Exit Code | Status |
|---|---|---|---|---|---|
| `-m pytest tests -q --tb=short` *(includes the `11` Phase-2 tests & `9` UI-auth tests)* | `1013 passed, 6 deselected` (`229.35s`) | **`1013 passed, 0 failed, 6 deselected, 15 warnings`** (`pytest` `267.25s`) | `284.96s` | `0` | **PASS** |
| `-m pytest -o addopts="" -m slow -q` | `6 passed, 247 deselected` (`30.19s`) | **`6 passed, 247 deselected, 3 warnings`** (`pytest` `26.85s`) | `43.52s` | `0` | **PASS** |
| `-m pytest tests/test_phase2_deployment_reliability.py -q` *(subset of `1013` — not additive)* | `11 passed` (`4.17s`) | **`11 passed, 0 failed, 3 warnings`** (`pytest` `4.06s`) | `17.95s` | `0` | **PASS** |
| `scripts/check_contract.py` | `8/8 PASS` (`:8000`) | **`8/8 PASS` (`TestClient`, `profile=gpu_full`, `institution-qa`, `9` X-Timing stages)** | `16.72s` | `0` | **PASS** |
| `scripts/verify_offline.py` | `10/10 PASS` | **`10/10 PASS` (`3` localhost connections, `0` WAN, live `institution-qa`)** | `22.12s` | `0` | **PASS** |
| `scripts/static_offline_audit.py` | `747` files, `0` violations | **`747` files scanned, `27` justified, `0` violations** | `45.59s` | `0` | **PASS** |
| `scripts/guard.py` | `24/25 PASS`, `requirements.txt` mismatch | `24/25 PASS`, `requirements.txt` mismatch (`33eaf6ea...` vs `5b90d07a...`, awaiting maintainer auth) | `0.18s` | `1` | **BLOCKED (Auth)** |
| Docker GPU Compose (`docker-compose.yml` + `docker-compose.gpu.yml`) | `3/3` `(healthy)` pre-reboot | Pre-reboot live runtime `PASS` (`3/3` healthy, `Internal=true`, GPU offload); host `com.docker.service` currently `Stopped` post-reboot | — | `0` (pre-reboot) / `1` (daemon stopped) | **PRE-REBOOT PASS / DAEMON STOPPED** |

*(Prior telemetry below — 15-category E2E & RSS probes — was measured in the immediately preceding closure sprint against live `institution-qa`; Docker/Compose defaults were hardened afterward and all regression/contract/offline suites above were re-executed after final edits.)*

---

## 2. Live Ollama 15-Category E2E Validation (`gpu_full`, Zero Degraded Fallbacks)

Executed against `TestClient(app)` with active production `.env` and live `institution-qa` on `127.0.0.1:11434`:

| # | Category | Role | HTTP | `X-Query-Type` | Refusal / Degraded | Conf | Latency (ms) | LLM (ms) | Cited Sources & Outcome |
|---|---|---|---|---|---|---|---|---|---|
| 01 | Academic regulations | `student_aarav` | `200` | `DOCUMENT_QUERY` | — | `0.50` | `7682.22` | `7553.1` | `attendance_policy_p1_c2`, `attendance_policy_2026_p1_c2` (live LLM) |
| 02 | Attendance reqs (`2026>2024`) | `student_aarav` | `200` | `DOCUMENT_QUERY` | — | `0.86` | `2922.51` | `2843.6` | `attendance_policy_2026_p1_c1`, `attendance_policy_2024_p1_c1` (`70%` supersedes `75%`) |
| 03 | Exam / detention policy | `student_aarav` | `200` | `DOCUMENT_QUERY` | — | `0.84` | `6258.72` | `6170.5` | `attendance_policy_2024_p1_c4`, `attendance_policy_2026_p1_c3` |
| 04 | Re-evaluation proc. | `student_aarav` | `200` | `DOCUMENT_QUERY` | — | `0.83` | `3912.70` | `3824.2` | `exam_policy_p1_c3`, `fee_structure_2026_p1_c2` (`Form EX-102`, `INR 500`, `14` days) |
| 05 | Authorized student DB | `student_aarav` | `200` | `DATABASE_QUERY` | — | `0.98` | `22.75` | `0.0` | `students:STU001` (`9.4` CGPA) |
| 06 | Department strength compare | `DIR001` | `200` | `DATABASE_QUERY` | — | `0.98` | `418.60` | `0.0` | `agg:v_students:count:department`, `agg:v_students:max:department` |
| 07 | Excel nominal (`COUNT(*)`) | `DIR001` | `200` | `DATABASE_QUERY` | — | `0.98` | `110.35` | `0.0` | `agg:imported_nominal_roll:library_dues` (`Total matching students: 901`) |
| 08 | Exact aggregate totals | `DIR001` | `200` | `DATABASE_QUERY` | — | `0.98` | `104.22` | `0.0` | `agg:v_students:count`, `agg:v_admitted_students:count` (`16` + `1,096` separate) |
| 09 | Hybrid DB + Doc (`STU005`) | `DIR001` | `200` | `HYBRID_QUERY` | — | `0.98` | `94.12` | `0.0` | `attendance:STU005:EC301/EC302` + `attendance_policy_*` |
| 10 | Ambiguous `strength` | `DIR001` | `200` | `DATABASE_QUERY` | — | `0.70` | `57.71` | `0.0` | `agg:v_students:count*`, `agg:v_admitted_students:count:section` |
| 11 | Unsupported HOD CS | `student_aarav` | `200` | `UNSUPPORTED_QUERY` | `out_of_scope` | `0.00` | `123.08` | `0.0` | Safe refusal (`0` student leak) |
| 12 | Greeting (`Hello`) | `student_aarav` | `200` | `SMALLTALK` | — | `0.00` | `39.31` | `0.0` | Offline privacy greeting |
| 13 | Cross-student `STU002` | `student_aarav` | `200` | `ACCESS_DENIED` | `access_denied` | `0.00` | `49.57` | `0.0` | Blocked cleanly |
| 14 | Forged `X-User-Id: DIR999` | Unauth + `SERVICE_TOKEN` | `401` | — | — | — | `4.37` | — | Rejected in `strict` mode without valid token |
| 15 | Upcoming `CS301` exam | `DIR001` | `200` | `UNSUPPORTED_QUERY` | `out_of_scope` | `0.00` | `47.18` | `0.0` | Blocked by Phase A adversarial rule |

---

## 3. Full-System Resource & Latency Benchmark (`gpu_full`, Live Ollama + Streamlit)

- **Startup & Endpoint Latencies**: Lifespan warm-up `6.90s` (total cold start incl. import `20.30s`); `GET /api/v1/health` cold `13.37 ms` / warm `2.20 ms`; router stages `4.6–81.8 ms`; E2E **P50 `99.17 ms`**, **P95 `7,682.22 ms`**; live Ollama LLM generation stages `2,052.8–7,553.1 ms` (sequential 5q: `67.97ms`, `2,052.80ms`, `28.32ms`, `3,320.25ms`, `77.16ms`); concurrent 2-worker (4 requests): all 4 returned `HTTP 200` (`3,133.64–3,369.81 ms`).
- **Process CPU RAM (Non-Double-Counted)**:
  - Active `gpu_full` stack (`py -3.10` earlier baseline): Backend `641.88 MiB` + Streamlit `54.86 MiB` + Ollama `1,073.96 MiB` = **`~1,770.70 MiB` (`~1.73 GiB`)**.
  - **Final Native Isolated `.venv-py311` Live Stack Benchmark (`Python 3.11.9` + CPU-PyTorch `2.15.0+cpu` + FastAPI + Streamlit + `ollama serve`)**: Backend `uvicorn` (`670.09 MiB`) + Streamlit (`60.17 MiB`) + Ollama (`1,074.61 MiB`) = **`1,804.87 MiB` (`~1.76 GiB`)**, boot/ready in `20.31s` (`warmup_seconds=6.76s`), live RAG `/api/v1/ask` `4,531.0 ms` (`conf=0.86`, `2` cites), well within `4–5.5 GB` preferred and `8 GB` mandatory budgets.
- **GPU VRAM (`nvidia-smi` Separate)**: `2,436–2,451 MiB` (`~2.38–2.39 GiB`) used out of `6,144 MiB` (`3,552–3,567 MiB` free) on native `.venv-py311` + `institution-qa` (`18%/82% CPU/GPU`).

---

## 4. Live GPU Docker Compose Runtime Verification (After Final Edit)

- **Containers & Health**: `local_qa_ollama` (`ollama/ollama:0.3.14`), `local_qa_backend` (`amipo-backend`), and `local_qa_ui` (`amipo-ui`) all reached `(healthy)` (`GET /api/v1/ready` unauthenticated `200`, initial warmup `7.9s`, `GET http://127.0.0.1:8501/` HTTP `200`).
- **Air-Gap & GPU Offload**: `amipo_internal_net` verified `Internal=true` (only network attached to `local_qa_ollama`; `/proc/net/route` has no default gateway `00000000` destination; `/dev/tcp/1.1.1.1/443` fails `Network is unreachable`). `ollama ps` reports `institution-qa:latest` loaded on **`7%/93% CPU/GPU`** (`8%/92% CPU/GPU` after rewarm) via `HARDWARE_PROFILE=gpu_full`.
- **Auth, RBAC & Compound QA (Docker)**: Guest public RAG returned `DOCUMENT_QUERY` (`confidence=0.86`, `2` sources `[attendance_policy_2026_p1_c1]`); guest private STU001 query denied (`ACCESS_DENIED`, `X-Refusal-Reason=access_denied`). Temporary local login (`admin_user`, cleaned up `local_credentials: 0`, `revoked_tokens: 0` post-test) verified `401` bad password, `200` login/session, authenticated `DATABASE_QUERY` (`0.98`, `1` source), authenticated compound `HYBRID_QUERY` (`0.98`/`3` sources without false guest denial), `200` logout + `401` revoked replay, and `401` expired token.
- **Restart & Persistence**: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml restart backend` became `/api/v1/ready` `200` in `9.92s` (`warmup_seconds=3.94`), preserving `58` ChromaDB chunks and SQLite records (`no -v` volume deletion).
- **Docker Footprint**: Container `docker stats` = `36.65 MiB` (`ui`) + `396.5 MiB` (`backend`) + `628.8 MiB` (`ollama`) = **`1,061.95 MiB` (`~1.04 GiB`)**; Windows host `vmmemWSL` (`3,510.6 MiB`) + Docker Desktop processes (`245.12 MiB`) = **`3,755.72 MiB` (`~3.67 GiB`)**; GPU VRAM = **`2,921–2,949 MiB / 6,144 MiB`**.
