# AMYPO PS7 — Offline Deployment & Operations Guide

> **Scope**: Native Windows deployment & containerized air-gapped Docker Compose deployment (`C:\Users\AnbuRithu\OneDrive\Desktop\amipo`).

---

## 1. Environment & Dependency Profile

| Component | Host Observed State | Containerized (`Dockerfile` / Compose) |
|---|---|---|
| **Python Runtimes** | Isolated **`.venv-py311`** (`Python 3.11.9`, `120` frozen packages in `requirements.py311.lock.txt`, `pip check` exit `0`, installed strictly offline from `dist/wheelhouse-py311-win` (`121` wheels, `353.95 MiB`), `torch==2.15.0+cpu`); Host `Python 3.10.8` (`pip check` exit `1` from unrelated `tensorflow 2.21.0`); `.venv-train` (`3.10.8` LoRA) | `python:3.11.8-slim` (multi-stage `builder` -> `backend` & `ui`) + `requirements.txt` + `docker/constraints.txt` (`torch==2.2.2+cpu`) |
| **Host Package Check** | `.venv-py311`: **`pip check` exits `0`** (`No broken requirements found`); Host `3.10.8`: `exit 1` (external `tensorflow`) | Clean isolated container build avoids host TF/protobuf skew |
| **Local LLM Engine** | Windows Ollama `v0.20.5` live via `ollama serve` on `127.0.0.1:11434` (`5` local models: `institution-qa`, `institution-qa-ft`, `qwen2.5:3b`, `phi3:mini`, `gemma3:4b`) | `ollama/ollama:0.3.14` (pinned for Qwen2.5 weight-tying support) on `internal_net` (`Internal=true`) |
| **Hardware Telemetry** | `15.71 GiB` RAM, 8 CPU cores, `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6,144 MiB`) — `app/main.py` auto-selects `gpu_full` (`18%/82% CPU/GPU`, `4096` ctx) | GPU via `docker-compose.gpu.yml` (`HARDWARE_PROFILE=${HARDWARE_PROFILE:-gpu_full}` on `backend`, `7%/93%–8%/92% CPU/GPU` on `local_qa_ollama`) |

---

## 2. Environment Secrets & Configuration (`.env`)

1. Workspace `.env` (untracked & `.gitignore`d — **never commit**) enforces fail-closed production settings:
   - `APP_ENV=production`
   - `ACCESS_MODE=strict` (prevents `SERVICE_TOKEN` alone without user identity from exposing private student rows; `pytest` stays isolated via `config.py`)
   - `ALLOW_DEMO_TOKENS=false`
   - `ENABLE_ADMIN=false`
   - Two distinct 64-hex random secrets for `AUTH_SECRET_KEY` and `SERVICE_TOKEN`.
2. On a clean clone without `.env`:
   ```powershell
   Copy-Item .env.example .env
   python -c "import secrets; print('AUTH_SECRET_KEY=' + secrets.token_hex(32)); print('SERVICE_TOKEN=' + secrets.token_hex(32))"
   ```
   Paste the two distinct keys into `.env`.
3. For temporary interactive Admin UI demo without altering `.env` on disk:
   ```powershell
   $env:APP_ENV = "development"
   $env:ENABLE_ADMIN = "true"
   $env:ALLOW_DEMO_TOKENS = "true"
   ```

---

## 3. Native Windows Deployment

1. Start Ollama from an **interactive desktop terminal** (Windows GUI/desktop session, avoiding headless init timeouts):
   ```powershell
   ollama serve
   ```
   Ensure `institution-qa` model exists (`ollama create institution-qa -f models/Modelfile` if needed).
2. Verify offline model cache & health checks:
   ```powershell
   python scripts/verify_offline.py
   ```
3. Launch Backend & UI in separate terminals:
   ```powershell
   # Terminal 1
   uvicorn app.main:app --host 127.0.0.1 --port 8000

   # Terminal 2
   streamlit run ui/app.py --server.port 8501
   ```
4. Access UI at `http://127.0.0.1:8501` and deep health check at `http://127.0.0.1:8000/api/v1/health?deep=true`.

---

## 4. Containerized Air-Gapped Deployment (Docker Compose)

1. Launch **Docker Desktop** (WSL2 backend) and confirm `docker version` reaches the Linux daemon (`nvidia` runtime active for GPU overlay).
2. Topology & readiness guarantees (`docker-compose.yml`, `docker-compose.gpu.yml`, `app/main.py`):
   - `amipo_internal_net`: `Internal=true` — `local_qa_ollama` (`ollama/ollama:0.3.14`) has zero WAN egress and zero host ports.
   - `amipo_frontend_net`: bridges `local_qa_backend` (`:8000`) and `local_qa_ui` (`:8501`).
   - `ServiceTokenMiddleware` exempts `/api/v1/ready` and `/ready` alongside `/api/v1/health*` so unauthenticated container `HEALTHCHECK` probes succeed (`start_period: 45s`).
   - `docker-compose.gpu.yml` sets `HARDWARE_PROFILE=${HARDWARE_PROFILE:-gpu_full}` on `backend` alongside GPU reservation on `ollama` (`7%/93%–8%/92% CPU/GPU` offload), keeping `mem_reservation: 1024m`.
3. Validate & start (preserving named volumes — never pass `down -v` in production):
   ```powershell
   docker compose config -q
   docker compose -f docker-compose.yml -f docker-compose.gpu.yml config -q
   docker compose up -d
   # Or with GPU:
   docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d
   ```

---

## 5. Data & Hygiene Notes for Deployment / Cloning

- **ChromaDB Index & Gitignored Segment Directories**: `data/chroma/chroma.sqlite3` (`3.33 MB`) is tracked while its HNSW segment directory (`data/chroma/493fd6b0-b8fe-4e09-91f0-b699da3f1884/`) is gitignored. On fresh clones without matching segment files on disk, either copy `data/chroma/` cleanly via offline volume mount or rebuild index via `app.ingestion.incremental`.
- **Untracked / Legacy Local Cleanup Candidates** (kept untouched during audit):
  - `amipo.db` (`0` bytes at repo root, `.gitignore`d — deprecated per `docs/STATUS_REPORT.md`; real DB is `data/database/institution.db`).
  - `docker-compose.yml.broken.bak`, `docker-compose.yml.pre-isolation.bak`, `docker-compose.yml.syntax-error.bak` (`.gitignore`d).
  - `uvicorn_err.log`, `uvicorn_out.log`, `.coverage`, `scratch/`, `vectorstore/` (`.gitignore`d).
  - `scripts/`: `56` unrelated NCCT `.py` helper scripts (plus `scratch_*.py` / `*_scratch_*`) alongside `114` AMIPO `.py` scripts — excluded from the clean AMIPO submission bundle (`dist/amipo_submission_candidate/`) while preserving the working tree.

---

## 6. Rollback Guidance

- **Application Code**: Revert selectively via `git restore <path>` per commit group without running destructive global resets (`git reset --hard` / `git clean -fd`).
- **Vector Store Backup**: Full pre-cleanup `data/chroma` + `data/processed` snapshot (`10` files, `104.15 MB`) is preserved in agent scratch storage (`backup_chroma_processed_20261125`).
- **Degraded Emergency Fallback**: If Ollama fails in production, keep `backend` running — `app/llm/circuit_breaker.py` automatically falls back to deterministic SQL and cited extractive document answers after 3 connection failures.

---

## 7. Final Release Gate Audits (Docker Runtime, Py 3.11 Wheelhouse, Compose Defaults)

- **Docker Runtime Closure**:
  - Previously verified live GPU Compose stack (`local_qa_ollama`, `local_qa_backend`, `local_qa_ui` `3/3` healthy, `amipo_internal_net` `Internal=true`, `7%/93%–8%/92% CPU/GPU` offload, `9.92s` restart, `1,061.95 MiB` container RAM / `3,755.72 MiB` host Docker+WSL RAM / `2,921–2,949 MiB` VRAM).
  - Following host/server restart, `com.docker.service` is `Stopped` (`Manual`, `npipe //./pipe/dockerDesktopLinuxEngine` unavailable). Exact restart commands:
    ```powershell
    # Run as Administrator if com.docker.service is Stopped, then launch Docker Desktop:
    Start-Service com.docker.service
    Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    # Wait until `docker info` succeeds, then recreate GPU containers cleanly (no `-v`):
    docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d
    ```
  - Static config validation (`docker compose config -q` and GPU overlay with `--env-file .env.example`) passes (`exit 0`, fail-closed `APP_ENV=production`, `ACCESS_MODE=strict`, `ALLOW_DEMO_TOKENS=false`, `ENABLE_ADMIN=false`).
- **Reproducible Python 3.11 Wheelhouse & Isolated Env**:
  - Created local CPU-PyTorch wheelhouse `dist/wheelhouse-py311-win/` (`121` wheels, `353.95 MiB`, `torch==2.15.0+cpu` eliminating `>2.5 GB` CUDA bloat and `CVE-2025-3000`).
  - Populated `.venv-py311` (`Python 3.11.9`) completely offline via `--no-index --find-links dist/wheelhouse-py311-win -r requirements.candidate.txt`; `pip check` exited `0`; froze `120` exact packages into `requirements.py311.lock.txt`.
  - Protected `requirements.txt` and `Dockerfile` remain untouched pending maintainer sign-off (see `docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md`).
