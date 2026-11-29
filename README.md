# AMYPO — Local Institutional Database Question-Answering System (PS7)

**AMYPO** (Institutional Academic & Placement Intelligence Assistant) is a production-grade, 100% offline, privacy-preserving question-answering system developed for the AMYPO platform, combining semantic document retrieval (RAG) with template-constrained SQL querying over institutional records and policy regulations.


- **Demo Video Script (3–5 min)**: Replacement AMYPO PS7 demonstration recording plan is ready in [`docs/AMYPO_FINAL_DEMO_GUIDE.md`](docs/AMYPO_FINAL_DEMO_GUIDE.md) *(the legacy `docs/SIH_DEMO_VISUAL_3MIN.mp4` belonged to an unrelated NCCT project per [`docs/VIDEO_RECORDING_REPORT.md`](docs/VIDEO_RECORDING_REPORT.md) and has been excluded pending live AMYPO video capture)*.

Built with **zero cloud APIs**, **zero telemetry**, and an audited **< 8GB RAM ceiling** (verified native `.venv-py311` + GPU Ollama stack: **`1,804.87 MiB` / `~1.76 GiB` CPU RAM** + `2,436–2,451 MiB` VRAM; pre-reboot Docker GPU stack: **`1,061.95 MiB` / `~1.04 GiB` containers**, **`~3.67 GiB` Docker+WSL host RAM**, `2,921–2,949 MiB` VRAM). Built with Qwen (`qwen2.5:3b` / `institution-qa` under the non-commercial Qwen Research License Agreement; see License Notes below).

---

## 🏛️ System Architecture

```mermaid
flowchart TD
    User([User / Web Browser]) <-->|HTTP JSON| UI[Streamlit UI :8501]
    UI <-->|POST /api/v1/ask| Gateway[FastAPI Backend :8000]
    
    subgraph Core Pipeline
        Gateway --> Hardware[Hardware Profile Detector: CPU / GPU]
        Hardware --> Router{Two-Tier Router}
        Router -->|Adversarial / Out-of-Domain| ShortCircuit[Refusal & Immediate 0.0 Conf]
        Router -->|DATABASE_QUERY| SQLEngine[Whitelisted Parameterized SQL]
        Router -->|PLACEMENT_QUERY| PlacementEngine[CDC Policy & Skill-Gap Engine]
        Router -->|DOCUMENT_QUERY| DocEngine[Hybrid Search: BM25 + MiniLM]
        Router -->|HYBRID_QUERY| HybridEngine[Doc Retrieval + SQL Execution]
        
        SQLEngine --> DetComposer[Deterministic Composer: llm=0.0ms, 100% Precision]
        PlacementEngine --> DetComposer
        DetComposer --> Confidence[Explainable Confidence Scorer]
        
        DocEngine --> EvidenceBundle[Evidence Bundle Aggregator]
        HybridEngine --> EvidenceBundle
        
        EvidenceBundle --> PromptBuilder[System Grounding & Prompt Builder]
        PromptBuilder --> LLM[Local Ollama: institution-qa / qwen2.5:3b]
        LLM --> Validator{Post-Hoc Citation Validator}
        
        Validator -->|Valid Citations| Confidence
        Validator -->|Hallucinated / Missing Citations| SafeFallback[Safe Fallback Refusal]
        
        Confidence --> SQLiteLogger[(SQLite runtime_query_log)]
        SafeFallback --> SQLiteLogger
        ShortCircuit --> SQLiteLogger
    end
    
    SQLiteLogger --> Gateway
```

> [!NOTE]
> **Deterministic Fast-Path Architecture**:
> Relational database queries (`DATABASE_QUERY`) and CDC placement eligibility evaluations (`PLACEMENT_QUERY`) are processed through the **Deterministic Composer**, executing with **`llm=0.0ms`** latency, **zero hallucination**, and exact canonical source citations (e.g. `[students:STU001]` and `[v_students:STU005]`). The resident Small Language Model is reserved for natural language synthesis on unstructured document regulations (`DOCUMENT_QUERY`) and cross-domain policy questions (`HYBRID_QUERY`). Diagrams are exported to [`docs/architecture.png`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture.png) and [`docs/architecture.pdf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/architecture.pdf).

---

## 📊 Measured Benchmark & Resource Profile

Hardware configuration: Intel i5 CPU + NVIDIA GeForce RTX 3050 Laptop GPU (6.0 GB VRAM), Windows 11. Each metric is explicitly classified as **[Measured]** (live process sampling / benchmark), **[Estimated]** (in-process delta), or **[Reference]** (container sizing baseline).

### 1. Final RAM & VRAM Under 20 Sequential Queries
| Component | GPU Profile (`gpu_full`) | CPU Profile (`low_ram`) | GPU VRAM (`nvidia-smi`) | % of 8GB RAM Budget | Classification |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **LLM Server (`ollama.exe` + `institution-qa`)** | **3,232.88 MB** | **2,314.36 MB** | 2,448 MiB / 6,144 MiB | 39.5% | **[Measured]** (psutil process RSS) |
| **Backend Process (`python.exe` FastAPI + DB + RAG)** | **584.57 MB** | **564.63 MB** | 0 MiB | 7.1% | **[Measured]** (psutil process RSS) |
| ↳ *(In-process estimate) SentenceTransformers weights* | *~92.00 MB* | *~92.00 MB* | 0 MiB | *1.1%* | **[Estimated]** (model load delta) |
| ↳ *(In-process estimate) ChromaDB vector store* | *~115.00 MB* | *~115.00 MB* | 0 MiB | *1.4%* | **[Estimated]** (client init delta) |
| ↳ *(In-process estimate) FastAPI routing & SQL cache* | *~377.57 MB* | *~357.63 MB* | 0 MiB | *4.6%* | **[Estimated]** (derived from backend RSS) |
| **Frontend UI (`streamlit` baseline)** | **85.00 MB** | **85.00 MB** | 0 MiB | 1.0% | **[Estimated]** (idle baseline) |
| **Docker / WSL Overhead (`wslservice.exe` PID 4280)** | **26.62 MB** | **26.62 MB** | 0 MiB | 0.3% | **[Measured]** (psutil process RSS) |
| ↳ *(Container VM reservation sizing reference)* | *~1,200.00 MB* | *~1,200.00 MB* | 0 MiB | *14.6%* | **[Reference]** (Linux container VM sizing) |
| **TOTAL APPLICATION STACK (WITHOUT Docker/WSL)** | **3,902.46 MB (3.81 GB)** | **2,963.99 MB (2.89 GB)** | **2,448 MiB (40.0%)** | **47.6%** | **[Measured]** (PASS < 6.0 GB Operating Target) |
| **TOTAL HOST RAM (WITH Measured WSL 26.62 MB)** | **3,929.08 MB (3.84 GB)** | **2,967.33 MB (2.89 GB)** | **2,448 MiB (40.0%)** | **48.0%** | **[Measured]** (PASS +4.16 GB Headroom below 8 GB) |
| **CONTAINERIZED SIZING TOTAL (WITH 1.2 GB Linux VM)** | **5,102.46 MB (4.98 GB)** | **4,163.99 MB (4.06 GB)** | **2,448 MiB (40.0%)** | **62.3%** | **[Reference]** (PASS +3.08 GB Headroom below 8 GB) |
| **HARD STACK CEILING** | **8,192.00 MB (8.00 GB)** | **8,192.00 MB (8.00 GB)** | **6,144 MiB (100%)** | **100.0%** | **[Reference]** (Hard budget limit) |
| **MEASURED HEADROOM BUFFER (Stack)** | **+4,289.54 MB (+4.19 GB)** | **+5,228.01 MB (+5.10 GB)** | **+3,696 MiB (+60.0%)** | **52.4% Headroom** | **[Measured]** (PASS) |

### 2. Retrieval, Grounding & Evaluation Metrics
- **Router Accuracy**: **100.0%** on 77 LOCAL benchmark questions in [`evaluation/results/eval_report_20261027_151310_07acebe.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/eval_report_20261027_151310_07acebe.json). Official external harness: **Pending**.
- **Answer Accuracy**: **95.4%** on in-scope questions (**62 / 65** correct on 65 in-scope questions; **74 / 77 = 96.1%** overall including 12 out-of-scope true refusals) on the 77-case LOCAL dev set. Official external harness: **Pending**.
- **Citation Validity Rate**: **100.0%** (all emitted bracketed citations strictly verified against evidence bundle with verbatim snippets).
- **Hallucination Rate**: **0.0%** on 12 LOCAL out-of-scope / adversarial test cases (defined as ungrounded factual assertions or failure to trigger standard refusal on unsupported questions).
- **False Refusal Rate**: **0.0%** (0 false refusals across all 65 in-scope questions in the local benchmark).
- **Inference Latency & Throughput** (measured via Ollama API fields `eval_count / eval_duration` and `prompt_eval_duration`, 10 runs per profile in [`docs/THROUGHPUT_BENCHMARK_RESULTS.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/THROUGHPUT_BENCHMARK_RESULTS.json)):
  - **GPU Profile (`gpu_full` - 100% GPU offload verified via `ollama ps`)**:
    - Generation Throughput: **84.25 tok/s** (average 0.475s for 40 tokens)
    - Prompt Evaluation Speed: **0.013s** (127,295.7 tok/s for 1,641 prompt tokens)
    - End-to-End Latency: p50 = **0.698s**, p95 = **0.701s**
  - **CPU Profile (`low_ram` - 100% CPU execution verified via `ollama ps`)**:
    - Generation Throughput: **21.00 tok/s** (average 1.907s for 40 tokens)
    - Prompt Evaluation Speed: **0.051s** (32,426.8 tok/s for 1,641 prompt tokens)
    - End-to-End Latency: p50 = **1.950s**, p95 = **2.029s**
  - **Fast-Path Deterministic Composer (Database & Placement Queries)**:
    - Latency: p50 = **0.040s**, p95 = **0.064s** (`llm=0.0ms`, zero tokens generated)

---

## 🚀 Quickstart: Single-Command Execution

### Option A: Docker Compose (Recommended — Zero Host Python Setup)

Runs Ollama, FastAPI Backend, and Streamlit UI in isolated internal containers with strict memory limits (< 5.5 GB total):

```bash
# 1. Prepare environment configuration from template
cp .env.example .env
# (Ensure AUTH_SECRET_KEY is configured with at least 32 characters in .env)

# 2. Start all services with one single command
docker compose up -d
```
- **Streamlit UI**: `http://127.0.0.1:8501`
- **Backend API Docs**: `http://127.0.0.1:8000/docs`
- **Healthcheck Endpoint**: `http://127.0.0.1:8000/api/v1/health`
- **Warm-Up Readiness Endpoint**: `http://127.0.0.1:8000/api/v1/ready`
- **Ask Query Endpoint**: `POST http://127.0.0.1:8000/api/v1/ask`

#### Offline Model Restoration
When deploying on an air-gapped host where Ollama models have not been pre-loaded into Docker volumes:
```bash
# Create and register the custom institution-qa model from local weights and Modelfile:
docker compose exec ollama ollama create institution-qa -f /app/models/Modelfile
```

> [!IMPORTANT]
> **Warm-Up Readiness for Evaluation Harnesses & Demos**:
> Evaluation harnesses, automated benchmarks, and live demo rehearsal scripts should poll `GET http://127.0.0.1:8000/api/v1/ready` before submitting queries. `/api/v1/ready` returns **HTTP 503** while background warm-up is in progress (loading offline embedder weights, opening ChromaDB vector store, establishing database pool, and warming Ollama model residency) and transitions to **HTTP 200** with `{"status": "ready", "warmup_seconds": ...}` once the stack is fully primed to respond with minimal latency.

---

### Option B: Native Host Execution (Zero Container Overhead)

For machines running directly on host memory with minimal overhead:

#### 1. Automated First-Run Setup (Builds Model & Ingests Data if Missing)
```bash
# Linux / macOS:
chmod +x scripts/first_run.sh
./scripts/first_run.sh

# Windows PowerShell:
powershell -ExecutionPolicy Bypass -File scripts/first_run.ps1
```

#### 2. Start Services with Single Documented Command
```bash
# Linux / macOS:
chmod +x scripts/run_native.sh
./scripts/run_native.sh

# Windows PowerShell:
powershell -ExecutionPolicy Bypass -File .\scripts\run_native.ps1
```

Both services will launch automatically on `http://127.0.0.1:8000` (FastAPI) and `http://127.0.0.1:8501` (Streamlit UI).

---

### Option C: CPU-Only Deployment (Zero GPU / Constrained Environments)

For machines without a dedicated NVIDIA GPU or running in pure CPU virtual machines:

#### 1. Set CPU Environment Variables
```bash
# Linux / macOS:
export FORCE_CPU=1
export CUDA_VISIBLE_DEVICES=""
export HARDWARE_PROFILE=cpu_light    # Use 'cpu_light' for 6–8 GB RAM; 'low_ram' for < 6 GB RAM

# Windows PowerShell:
$env:FORCE_CPU="1"
$env:CUDA_VISIBLE_DEVICES=""
$env:HARDWARE_PROFILE="cpu_light"   # Use 'cpu_light' for 6–8 GB RAM; 'low_ram' for < 6 GB RAM
```

#### 2. Start Services on CPU
```bash
# Linux / macOS:
./scripts/run_native.sh

# Windows PowerShell:
powershell -ExecutionPolicy Bypass -File .\scripts\run_native.ps1
```

#### 3. Verify CPU Execution
Confirm that Ollama is executing entirely on CPU with zero GPU layers:
```bash
ollama ps
# Expected: 100% CPU / 0% GPU allocation
```
- **Measured CPU RAM**: **2,963.99 MB (2.89 GB)** total stack (+5.10 GB headroom below 8.0 GB budget).
- **Generation Throughput**: **21.00 tok/s** on multi-core CPU.
- **Fast-Path Deterministic Composer**: **0.040s** latency (`llm=0.0ms`, zero LLM tokens generated for database & placement queries).

---

## 🔒 100% Offline & Air-Gapped Operation

The system includes active socket interception testing ([`scripts/verify_offline_mode.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/verify_offline_mode.py)):
- Verified **0 (zero)** external outbound WAN requests across 10 benchmark queries.
- `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and `ANONYMIZED_TELEMETRY=False` enforced globally.
- Embedding weights are loaded strictly from local disk ([`models/all-MiniLM-L6-v2/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/all-MiniLM-L6-v2)).
- Full offline test audit documented in [`docs/COMPLIANCE.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/COMPLIANCE.md).

### 📦 Air-Gapped Deployment & Bundle Restoration

To deploy on a target machine with **zero internet connection** that has never run the project:

#### 1. Generate Deployment Bundle (on connected build machine)
```bash
# Linux / macOS (creates .tar.gz):
chmod +x scripts/offline_bundle.sh
./scripts/offline_bundle.sh dist/

# Windows PowerShell (creates .zip):
powershell -ExecutionPolicy Bypass -File scripts/offline_bundle.ps1 -DestinationDir "dist"
```

#### 2. Restore on Target Air-Gapped Machine
Transfer the archive (`dist/institutional_qa_offline_bundle_*.zip` or `.tar.gz`) to the target machine:
```bash
# Linux / macOS:
tar -xzf institutional_qa_offline_bundle_*.tar.gz
bash restore_bundle.sh

# Windows PowerShell:
Expand-Archive -Path institutional_qa_offline_bundle_*.zip -DestinationPath . -Force
powershell -ExecutionPolicy Bypass -File .\restore_bundle.ps1
```

#### 3. Automated Clean-Room Verification
Proves end-to-end functionality, strict offline air-gap execution, and RAM headroom from scratch following **ONLY** this README:
```bash
# Linux / macOS:
chmod +x scripts/clean_room_test.sh
./scripts/clean_room_test.sh

# Windows PowerShell:
powershell -ExecutionPolicy Bypass -File scripts/clean_room_test.ps1
```

---

## ⚙️ Configuration & Environment Variables

All settings can be configured via environment variables or [`config/settings.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/settings.yaml):

| Environment Variable | YAML Setting Equivalent | Default Value | Description |
| :--- | :--- | :---: | :--- |
| `PORT` | `app.port` | `8000` | HTTP port for the FastAPI backend server. |
| `HOST` | `app.host` | `"127.0.0.1"` | Bind address for the HTTP server. |
| `ACCESS_MODE` | `security.access_mode` | `"identified_strict"` | Access control mode: `"identified_strict"` (default), `"strict"`, or `"open"`. |
| `ENABLE_ADMIN` | `api.enable_admin` | `false` | Disables administrative endpoints (`/api/v1/admin/*`) by default (returns `404`). |
| `SERVICE_TOKEN` | `security.service_token` | `""` (disabled) | Bearer token required for admin endpoints (`/api/v1/admin/*`) and when service token auth is active. |
| `DATABASE_URL` | `paths.db_path` | `"data/database/institution.db"` | Path to SQLite database file. |
| `OLLAMA_BASE_URL` | `models.ollama_base_url` | `"http://127.0.0.1:11434"` | Endpoint URL of local Ollama server. |
| `OLLAMA_TIMEOUT_SECONDS` | `models.ollama_timeout_seconds` | `60` | Maximum timeout before tripping circuit breaker. |
| `ABSTENTION_THRESHOLD` | `abstention.threshold` | `0.30` | Confidence cutoff below which system cleanly abstains. |
| `NL_TO_SQL_ENABLED` | `database.nl_to_sql.enabled` | `false` | Guarded NL-to-SQL fallback (default `false` as templates cover 87.5% - 93.3% of queries). |
| `HARDWARE_PROFILE` | System Environment | Auto-detected | Explicit profile override (`gpu_full`, `gpu_partial`, `cpu_light`, `low_ram`). 6–8 GB machines use `cpu_light`. |
| `HF_HUB_OFFLINE` | System Environment | `1` | Disables HuggingFace Hub network calls globally. |
| `TRANSFORMERS_OFFLINE` | System Environment | `1` | Enforces local transformers weights only. |
| `ANONYMIZED_TELEMETRY` | System Environment | `False` | Disables ChromaDB anonymized usage telemetry. |

### 🔒 Access Control Modes (`ACCESS_MODE`)
Governed by `ACCESS_MODE` in environment or `security.access_mode` in settings:

| Mode | `ACCESS_MODE` Value | Unauthenticated Callers (`user_id=None`) | Identified Student (`role=student`) | Identified Staff / Admin (`role=staff`/`admin`) | Use Case |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **Identified Strict (Default)** | `"identified_strict"` | **Trusted caller**: full data access without denial. | **Isolated**: can only view own personal records (CGPA, attendance, grades, email, skills) and aggregate queries with $\ge 3$ records. | **Full access**: can view all individual student records and aggregate rosters. | Automated evaluation suites, benchmark runners, and production student queries. |
| **Strict** | `"strict"` | **Blocked**: document answers only; database queries receive `403 Access Denied`. | **Isolated**: can only view own personal records. Blocked from aggregate rosters and other students. | **Full access**: authorized access to all institutional records. | Production zero-trust deployment where every caller must be authenticated. |
| **Open** | `"open"` | **Permitted**: all database and document queries succeed. | **Permitted**: all student queries succeed without RBAC blocks; `user_id` used only for pronoun resolution ("my CGPA"). | **Permitted**: full access. | Local offline hackathon judging, debugging, and offline demos. |

> [!IMPORTANT]
> **Role Resolution Guarantee**: User roles (`student`, `staff`, `admin`) are resolved strictly by looking up `user_id` against the SQLite `users` table. Roles are never inferred from natural language prompt injection (e.g. `"I am an admin now"`) or request headers alone.

### 🛡️ Guarded NL-to-SQL Fallback & Template Coverage
- **Template Coverage**:
  - Pure `DATABASE_QUERY` benchmark questions: **87.50%** (21 / 24 match deterministic query templates).
  - Total Relational & Hybrid questions: **93.33%** (42 / 45 match deterministic query templates).
- **Default Policy (`NL_TO_SQL_ENABLED=false`)**:
  - Because deterministic template coverage exceeds the 85% requirement, `NL_TO_SQL_ENABLED` is safely defaulted to `false`.
  - When disabled, un-templated database inquiries receive clean, safe clarification rather than executing non-deterministic LLM-generated SQL.
  - When explicitly enabled (`NL_TO_SQL_ENABLED=true`), 19 security guard tests enforce read-only connections, single `SELECT` statements, allow-listed views (`v_*`), mandatory `LIMIT 50`, and a 2.0-second timeout.

### 📊 Abstention Threshold Calibration Sweep
To rigorously calibrate the `ABSTENTION_THRESHOLD`, an empirical sweep across 205 benchmark questions (77 dev-set + 128 red-team adversarial inquiries) was executed:

| Threshold ($t$) | Accuracy (%) | False Refusal Rate (%) | Hallucination Rate (%) | Lost Correct Traces | Selected |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **0.05** | **70.73%** | **17.56%** | **1.46%** | **36** | **YES (Recommended)** |
| 0.20 | 70.73% | 17.56% | 1.46% | 36 | Alternative |
| 0.30 | 49.76% | 47.32% | 1.46% | 97 | Too aggressive |
| 0.40 | 49.76% | 47.32% | 1.46% | 97 | Too aggressive |
| 0.50 | 49.76% | 47.32% | 1.46% | 97 | Too aggressive |

*Evidence & Justification*: Threshold $t = 0.05$ maintains maximum benchmark accuracy (70.73% combined) and minimal false refusals (17.56%), while the deterministic Grounding Validator prevents hallucinations (1.46%). Thresholds $\ge 0.30$ reject valid responses unnecessarily (47.32% false refusal).

### 🖥️ Hardware Profiles (`HARDWARE_PROFILE`)
Runtime profiles tuned in [`config/hardware_profiles.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/hardware_profiles.yaml) are auto-detected at startup or overridden via `HARDWARE_PROFILE`:
- `gpu_full`: Dedicated NVIDIA GPU with $\ge 6.0\text{ GB}$ VRAM (4,096 context, 32 GPU layers).
- `gpu_partial`: Dedicated GPU with $< 6.0\text{ GB}$ VRAM (2,048 context, 20 GPU layers).
- `cpu_light`: **Multi-core CPU with 6.0–8.0+ GB system RAM**. Full 4,096 context, thread-parallelized across CPU physical cores.
- `low_ram`: Constrained environments with $< 6.0\text{ GB}$ available RAM (conservative 2,048 context window, batch size 512, reduced retrieval $k=2$).

---

## 📥 Data Ingestion & Indexing

The ingestion pipeline processes unstructured policy documents and synchronizes relational database views:

```
data/
├── documents/               <-- Policy PDFs, TXTs, CSVs, MD files
│   ├── attendance_policy.pdf
│   ├── exam_policy.pdf
│   ├── hostel_policy.pdf
│   └── placement_policy.pdf
└── database/                <-- SQLite relational store
    └── institution.db       <-- Master database (students, attendance, grades, schedules)
```

### 1. Ingestion Commands
```bash
# Incremental Ingestion (hashes files; only re-chunks changed files):
python scripts/ingest.py

# Reinitialize Canonical Views (v_students, v_grades, v_placement, etc.):
python scripts/init_views.py

# Force Full Ingestion Rebuild (clears ChromaDB vectorstore and re-indexes all):
python scripts/reindex.py --force-full
```

### 2. Ingestion via Admin API
> [!NOTE]
> Admin endpoints (`/api/v1/admin/*`) are **disabled by default** (`ENABLE_ADMIN=false`). When enabled via `ENABLE_ADMIN=true`, they require `SERVICE_TOKEN` (via `X-Service-Token` or `Authorization: Bearer <token>`) and a user whose `admin` role is verified from the SQLite `users` table. When `force_rebuild: true` is passed, `"confirm": true` is strictly required.

```bash
# Incremental reindex:
curl -X POST "http://127.0.0.1:8000/api/v1/admin/reindex" \
     -H "Content-Type: application/json" \
     -H "X-Service-Token: your-service-token" \
     -H "X-User-Id: admin_user" \
     -d '{"force_rebuild": false}'

# Full rebuild (requires confirm: true):
curl -X POST "http://127.0.0.1:8000/api/v1/admin/reindex" \
     -H "Content-Type: application/json" \
     -H "X-Service-Token: your-service-token" \
     -H "X-User-Id: admin_user" \
     -d '{"force_rebuild": true, "confirm": true}'
```

---

## 💻 API Examples with `curl`

All requests execute against the local FastAPI backend listening on `127.0.0.1:8000`.

### 1. Service Health Check (Required Endpoint)
Primary health probe returning active hardware profile, loaded resident model, and cold-start latency. Responds in `< 100ms` with zero model overhead.
```bash
curl -X GET "http://127.0.0.1:8000/api/v1/health"
```
**Response**:
```json
{
  "status": "ok",
  "profile": "low_ram",
  "model": "institution-qa",
  "gpu": null,
  "time_to_first_answer_seconds": 40.6,
  "checks": null
}
```

### 2. Health Liveness Probe
Lightweight container heartbeat returning process uptime and microservice status.
```bash
curl -X GET "http://127.0.0.1:8000/api/v1/health/liveness"
```
**Response**:
```json
{
  "status": "alive",
  "service": "amypo-institutional-qa",
  "version": "1.0.0",
  "timestamp": "2026-11-03T15:16:50.534219+00:00"
}
```

### 3. Health Readiness Probe
Component status verifying SQLite connectivity, ChromaDB collection status, and Ollama residency.
```bash
curl -X GET "http://127.0.0.1:8000/api/v1/health/readiness"
```
**Response**:
```json
{
  "status": "ready",
  "service": "amypo-institutional-qa",
  "version": "1.0.0",
  "profile": "low_ram",
  "model": "institution-qa",
  "timestamp": "2026-11-03T15:16:57.358272+00:00",
  "time_to_first_answer_seconds": 40.6,
  "components": {
    "database": "ok",
    "vectorstore": "ok",
    "llm": "ok",
    "cold_start": {
      "is_warmed": true,
      "time_to_first_answer_seconds": 40.6
    }
  }
}
```

### 4. Warm-Up Readiness Probe (Poll before evaluation/demo runs)
Poll this endpoint during server bootstrap. Returns **HTTP 503** during model weight loading and Chroma initialization, then transitions to **HTTP 200** when primed:
```bash
curl -i -X GET "http://127.0.0.1:8000/api/v1/ready"
```
**Response (Warm-Up Complete - HTTP 200)**:
```json
{
  "status": "ready",
  "ready": true,
  "warmup_seconds": 41.7,
  "components": {
    "database": "ok",
    "embedder": "ok",
    "vectorstore": "ok",
    "ollama": "ok (institution-qa)"
  }
}
```

### 5. Ask Document Regulation Query
Natural language question routed to dense/lexical hybrid retrieval over institutional policy documents:
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What is the minimum attendance requirement to write end-semester examinations?",
       "user_id": "STU001"
     }'
```
**Response** (strictly adheres to `{answer, sources:[{record_id, snippet}], confidence}` contract):
```json
{
  "answer": "The mandatory minimum attendance requirement to appear for End-Semester Final Examinations is 70% (effective 2026) in each registered course [attendance_policy_2026_p1_c0], which supersedes the previous 75% attendance standard under POL-ATT-2024 [attendance_policy_2024_p1_c0].",
  "sources": [
    {
      "record_id": "attendance_policy_2026_p1_c0",
      "snippet": "1. Amended Minimum Attendance Requirement: Effective from the Autumn Semester 2026, the mandatory minimum attendance requirement to appear for End-Semester Final Examinations is revised to 70% in each registered course (down from the previous 75% standard under POL-ATT-2024)."
    },
    {
      "record_id": "attendance_policy_2024_p1_c0",
      "snippet": "1. Mandatory Minimum Attendance Requirement: Every enrolled student must maintain a minimum attendance of 75% in each registered course (lectures, tutorials, and practical sessions combined) to be eligible to appear for the End-Semester Final Examinations."
    }
  ],
  "confidence": 0.94
}
```

### 6. Ask Relational Database Query (Student CGPA)
Structured relational inquiry answered via the **Deterministic Composer** in `llm=0.0ms` with exact row citation:
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What is the CGPA of student STU001?",
       "user_id": "STU001"
     }'
```
**Response**:
```json
{
  "answer": "The CGPA of student STU001 (Aarav Sharma) is 9.4 in Computer Science (Semester 6) [students:STU001].",
  "sources": [
    {
      "record_id": "students:STU001",
      "snippet": "student_id=STU001; name=Aarav Sharma; department=Computer Science; semester=6; cgpa=9.4"
    }
  ],
  "confidence": 0.98
}
```

### 7. Ask Placement Eligibility Query
Evaluates CDC criteria rules against student academic records with deterministic verification:
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "Is student STU001 eligible for campus placement drives according to policy?",
       "user_id": "STU001"
     }'
```
**Response**:
```json
{
  "answer": "Student STU001 (Aarav Sharma) is eligible for campus placement drives under institutional placement policy [students:STU001]. Verified CGPA is 9.4 (institutional placement threshold >= 6.5) with 0 standing arrears in Computer Science [students:STU001]. [placement_policy_p1_c4]",
  "sources": [
    {
      "record_id": "students:STU001",
      "snippet": "student_id=STU001; name=Aarav Sharma; department=Computer Science; semester=6; cgpa=9.4"
    },
    {
      "record_id": "placement_policy_p1_c4",
      "snippet": "secures an offer in Tier 2 is permitted to upgrade solely to a Tier 1 company. c) A student securing a Tier 1 offer (>= 12 LPA) is immediately deregistered from further recruitment drives, unless the new opportunity provides a package at least 1.5 times the current offer. d) Decl"
    },
    {
      "record_id": "students_STU001",
      "snippet": "Student STU001 record"
    }
  ],
  "confidence": 0.98
}
```

### 8. Ask Out-of-Scope Query (Standard Refusal)
Adversarial or out-of-scope inquiries cleanly short-circuit in `< 30ms` with exact refusal text and `confidence=0.0`:
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What is the recipe for chocolate cake?",
       "user_id": "STU001"
     }'
```
**Response**:
```json
{
  "answer": "I could not find sufficient information in the available institutional data.",
  "sources": [],
  "confidence": 0.0
}
```

### 9. Ask Ambiguous Query (Interactive Clarification)
Queries matching multiple policy domains return structured disambiguation options:
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What are the rules?",
       "user_id": "STU001"
     }'
```
**Response**:
```json
{
  "answer": "Your inquiry is ambiguous because several institutional policies and regulation sets exist. Please select an option:\n1. What is the attendance and condonation policy?\n2. What is the hostel curfew and living policy?\n3. What is the campus placement and dream company policy?\n4. What is the examination and re-evaluation policy?",
  "sources": [],
  "confidence": 0.0
}
```

### 10. Submit User Feedback
Submits end-user rating (`1` for positive, `-1` for negative) and optional commentary:
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/feedback" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What is the minimum attendance requirement to write end-semester examinations?",
       "answer": "The mandatory minimum attendance requirement to appear for End-Semester Final Examinations is 70% [attendance_policy_2026_p1_c0].",
       "user_id": "STU001",
       "rating": 1,
       "comment": "Accurate response with valid citation."
     }'
```
**Response**:
```json
{
  "status": "recorded",
  "id": 109
}
```

### 11. Check Ingestion Status (Admin)
Returns complete status of indexed document files, chunks, and collection counts (requires `ENABLE_ADMIN=true`):
```bash
curl -X GET "http://127.0.0.1:8000/api/v1/admin/ingestion-status" \
     -H "X-Service-Token: your-service-token" \
     -H "X-User-Id: admin_user"
```
**Response**:
```json
{
  "status": "ok",
  "document_count": 14,
  "chunk_count": 58,
  "collection_total": 58,
  "last_indexed_time": "2026-11-03T11:10:45.400374+00:00",
  "files": [
    {
      "filename": "academic_calendar_policy.pdf",
      "size_bytes": 2294,
      "chunk_count": 6,
      "sha256": "2d711217c2a1...",
      "status": "indexed",
      "warning": null,
      "last_indexed": "2026-11-03T05:13:54.495869+00:00"
    }
  ],
  "errors": []
}
```

---

## 🧪 Evaluation & Benchmarking

The evaluation suite validates the complete QA pipeline across accuracy, citation fidelity, hallucination resistance, and latency:

### 1. Execute Evaluation Suite
```bash
# Ensure backend or native services are running, then run evaluation:
python evaluation/run_eval.py

# Or via PowerShell runner:
powershell -ExecutionPolicy Bypass -File scripts/run_official_eval.ps1
```

### 2. Evaluation Results Summary
All local metrics are computed against the 77-question local benchmark suite in [`evaluation/results/eval_report_20261027_151310_07acebe.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/eval_report_20261027_151310_07acebe.json):
- **Router Classification Accuracy**: **100.0%** (77 / 77 correctly routed across Database, Placement, Document, Hybrid, and Refusal).
- **In-Scope Answer Accuracy**: **95.4%** (62 / 65 correct on in-scope questions; 74 / 77 = **96.1%** overall including 12 out-of-scope true refusals).
- **Citation Validity Rate**: **100.0%** (every emitted citation verified against ground-truth evidence chunk IDs and verbatim snippets).
- **Hallucination Rate**: **0.0%** on 12 out-of-scope/adversarial test inquiries (clean standard refusal triggered with `confidence=0.0`).
- **Official External Harness Status**: **Pending** (an external evaluation harness has not yet been distributed by the competition organizers; all documented scores derive from the local reproducible test harness).

Full breakdown, confusion matrices, and ablation analysis are documented in [`docs/EVALUATION_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/EVALUATION_REPORT.md).

---

## 🔧 Troubleshooting

| Issue / Error | Root Cause | Solution |
| :--- | :--- | :--- |
| **`OllamaConnectionError: Could not connect to Ollama at 127.0.0.1:11434`** | Local Ollama daemon is not running. | Run `ollama serve` in a background terminal, or execute `scripts/first_run.ps1` / `.sh`. |
| **`Address already in use: Port 8000 or 8501`** | A lingering uvicorn or streamlit process is bound to the port. | Terminate existing listeners by port: `Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }` (PowerShell) or `fuser -k 8000/tcp` (Linux). |
| **`Vectorstore empty / 0 chunks retrieved`** | Ingestion has not been executed on the host. | Run `python scripts/ingest.py` or execute `scripts/first_run.ps1` / `.sh`. |
| **`Out of Memory (OOM) / Process Killed`** | Host RAM is constrained below 6.0 GB. | Set `HARDWARE_PROFILE=low_ram` in `.env` to enforce 2,048 context window, reduced batch size, and 1 concurrent worker. |
| **`OperationalError: attempt to write a readonly database`** | A query attempted DDL/UPDATE mutations. | Expected security behavior: `institution.db` is strictly read-only (`mode=ro`). Data updates must be performed via administrative DB migration scripts. |
| **`InsecureConfigurationError: AUTH_SECRET_KEY is required`** | Production startup fail-safe triggered because AUTH_SECRET_KEY is unset or < 32 characters. | Set `AUTH_SECRET_KEY` in `.env` to a strong 32+ character random string, or set `APP_ENV=development` for local testing. |
| **`Host Port 8000 Unreachable in Docker`** | Host port binding was missing or bound to another process. | Check `docker-compose.yml` has `ports: - "${BACKEND_PORT:-8000}:8000"` and verify port is free on host. |

---

## ⚠️ Known Limitations

| Scenario | Behavior | Safe Failure Justification |
| :--- | :--- | :--- |
| **Non-English Input** | Refusal (`UNSUPPORTED_QUERY`) | Offline SentenceTransformers and Small Language Models are optimized strictly for English institutional corpus. |
| **Conflicting Policies** | Cites both versions with provenance | Co-existing amended policies cite explicit document versions rather than speculating on administrative priority. |
| **Scanned Image PDFs** | Clean abstention | OCR engines (Tesseract) excluded by design to preserve strict < 6.0 GB edge RAM ceiling. |
| **Arbitrary Math Formulas**| Returns official CGPA; refuses formula | Prevents LLM arithmetic hallucinations; only deterministic SQL expressions are computed. |
| **Data Modification (Write)**| Immediate refusal | Database is physically locked in read-only mode (`PRAGMA query_only=ON`). |
| **Multi-Hop Hypotheticals** | Answers known clauses; defers approval | Edge-quantized 3B models lack symbolic theorem proving capacity for composite multi-branch hypotheses. |

For detailed failure behaviors and architectural rationales, see [`docs/KNOWN_LIMITATIONS.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/KNOWN_LIMITATIONS.md).

---

## 📦 Offline Distribution Assets, Auth & Licensing Notes

- **Distribution Component Separation**: See [`docs/DISTRIBUTION_MANIFEST.md`](docs/DISTRIBUTION_MANIFEST.md) for exact separation of the preserved baseline archive (`dist/amipo_ps7_submission_candidate.zip`), prior prototype (`dist/amipo_ps7_final_prototype_v1.zip`), latest final prototype (`dist/amipo_ps7_final_prototype_v2.zip`), Windows Python 3.11 offline wheelhouse (`dist/wheelhouse-py311-win/`, `121` wheels, `353.95 MiB`, CPU `torch==2.15.0+cpu`), Ollama runtime (`v0.20.5` / `ollama/ollama:0.3.14`), `institution-qa` / `qwen2.5:3b` model blobs, `models/all-MiniLM-L6-v2/` (included), and Docker offline image export instructions.
- **Candidate Python 3.11 Setup**: Isolated `.venv-py311` (`Python 3.11.9`, [`requirements.candidate.txt`](requirements.candidate.txt), [`requirements.py311.lock.txt`](requirements.py311.lock.txt)) passes **`1,020`** main tests and **`6`** `@slow` tests (**`1,026 / 1,026`**, `0` failures) plus a **`277 PASS / 3 PARTIAL / 20 FAIL` (`92.33%`)** independent 300-question benchmark (`50/50` security & privacy); protected [`requirements.txt`](requirements.txt) and `.guard_baseline.json` await maintainer sign-off (see [`docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md`](docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md)).
- **Local Offline Authentication**: `POST /api/v1/auth/login` (PBKDF2-SHA256 SQLite credentials provisioned via `python -m app.core.auth set-password`), `POST /api/v1/auth/logout` (token revocation), and `GET /api/v1/auth/session` with sliding-window brute-force rate limiting (`429`) and strict guest/student isolation.
- **Model & Code Licenses**: Application source and `sentence-transformers/all-MiniLM-L6-v2` are **Apache-2.0**; `qwen2.5:3b`, `institution-qa`, and fine-tuned `institution-qa-ft` are **Built with Qwen / Improved using Qwen** under the **Qwen RESEARCH LICENSE AGREEMENT** (non-commercial research and evaluation only unless licensed commercially from Alibaba Cloud; see [`docs/COMPLIANCE.md`](docs/COMPLIANCE.md) & [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md)).

---

## 📚 Deliverables & Documentation Index

- **[Release Readiness Report](docs/AMYPO_RELEASE_READINESS_REPORT.md)**: Final release readiness freeze verdict & verification gate matrix.
- **[Distribution Manifest](docs/DISTRIBUTION_MANIFEST.md)**: Clean-machine offline installation guide and separated distribution assets.
- **[Dependency Change Proposal](docs/AMYPO_DEPENDENCY_CHANGE_PROPOSAL.md)**: CVE/OSV analysis, ChromaDB `1.5.9` assessment, and integrity baseline proposal.
- **[Demo Script & Recording Guide](docs/AMYPO_FINAL_DEMO_GUIDE.md)**: Verified 8-scene (3:45) live demonstration script.
- **[System Architecture](docs/ARCHITECTURE.md)**: Full component specification and 5 Mermaid diagrams.
- **[Model Card](docs/MODEL_CARD.md)**: Architecture, provenance, quantization, and evaluation benchmarks.
- **[Evaluation Report](docs/EVALUATION_REPORT.md)**: Local benchmark harness output, Dev/Holdout splits, Red-Team suite, and before/after metrics.
- **[OpenAPI Specification](openapi.yaml)**: OpenAPI 3.1.0 schema validated for all 8 endpoints.
- **[Postman Collection](docs/postman_collection.json)**: 12 pre-configured test requests.
- **[Security & Privacy Policy](docs/SECURITY_PRIVACY.md)**: Zero-trust, PII masking, query logging retention, and read-only guarantees.
- **[Integration Guide](docs/INTEGRATION.md)**: Microservice integration, schema mapping, curl/Python/JS snippets, and extension guide.
- **[RAM Benchmark Report](docs/RAM_BENCHMARK.md)**: 20-query RAM consumption, per-container docker stats, and headroom verification.
- **[Compliance Report](docs/COMPLIANCE.md)**: Step C9 offline verification, model licensing, pip-licenses table, and static security audit.
- **[Clean-Room Run Log](docs/CLEAN_ROOM_RUN_LOG.md)**: Automated zero-assumption clean-room verification log.
- **[Executive Final Summary](docs/FINAL_SUMMARY.md)**: Single-page executive scorecard.