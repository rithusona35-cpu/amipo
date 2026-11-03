# Local Institutional Database Question-Answering System (PS7)

A production-grade, 100% offline, privacy-preserving question-answering system combining semantic document retrieval (RAG) with template-constrained SQL querying over institutional records and policy regulations.

Built with **zero cloud APIs**, **zero telemetry**, and an audited **< 8GB RAM ceiling** (measured peak under continuous load: **2.89 GB / 36.2%** of budget; clean-room steady-state: **1.65 GB / 20.6%**).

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
        Router -->|DOCUMENT_QUERY| DocEngine[Hybrid Search: BM25 + MiniLM]
        Router -->|DATABASE_QUERY| SQLEngine[Whitelisted Parameterized SQL]
        Router -->|PLACEMENT_QUERY| PlacementEngine[CDC Policy & Skill-Gap Engine]
        Router -->|HYBRID_QUERY| HybridEngine[Doc Retrieval + SQL Execution]
        
        DocEngine --> EvidenceBundle[Evidence Bundle Aggregator]
        SQLEngine --> EvidenceBundle
        PlacementEngine --> EvidenceBundle
        HybridEngine --> EvidenceBundle
        
        EvidenceBundle --> PromptBuilder[System Grounding & Prompt Builder]
        PromptBuilder --> LLM[Local Ollama: institution-qa / qwen2.5:3b]
        LLM --> Validator{Post-Hoc Citation Validator}
        
        Validator -->|Valid Citations| Confidence[Explainable Confidence Scorer]
        Validator -->|Hallucinated / Missing Citations| SafeFallback[Safe Fallback Refusal]
        
        Confidence --> SQLiteLogger[(SQLite runtime_query_log)]
        SafeFallback --> SQLiteLogger
    end
    
    SQLiteLogger --> Gateway
```

---

## 📊 Measured Benchmark & Resource Profile

All numbers are measured on live host hardware (Intel i5 CPU + NVIDIA RTX 3050 Laptop GPU, Windows 11):

### 1. Final Measured RAM Under 20 Sequential Queries
| Component | GPU Profile (`gpu_full`) | CPU Profile (`cpu_light` / `low_ram`) | % of 8GB Budget (Peak) | Measurement Type |
| :--- | :---: | :---: | :---: | :--- |
| **LLM Server (`ollama.exe` + `qwen2.5:3b`)** | **838.70 MB** | **2,314.36 MB** | 28.3% | Measured via `psutil` process RSS |
| **Backend Process (`python.exe` FastAPI + DB + RAG)** | **564.37 MB** | **564.63 MB** | 6.9% | Measured via `psutil` process RSS |
| ↳ *(In-process estimate) SentenceTransformers weights* | *~92.00 MB* | *~92.00 MB* | *1.1%* | *Estimate via before/after load delta* |
| ↳ *(In-process estimate) ChromaDB vector store* | *~115.00 MB* | *~115.00 MB* | *1.4%* | *Estimate via before/after client init delta* |
| ↳ *(In-process estimate) FastAPI routing & SQL cache* | *~357.37 MB* | *~357.63 MB* | *4.4%* | *Derived: total backend minus model estimates* |
| **Frontend UI (`streamlit` baseline)** | **85.00 MB** | **85.00 MB** | 1.0% | Estimate / Measured process (~84.6 MB) |
| **Docker / WSL Overhead (`vmmemWSL` / `wslservice`)** | **3.34 MB** | **3.34 MB** | 0.04% | Measured native Windows host overhead |
| ↳ *(Container VM reservation sizing reference)* | *~1,200.00 MB* | *~1,200.00 MB* | *14.6%* | *Reference sizing for Linux container VM* |
| **TOTAL APPLICATION STACK (WITHOUT Docker/WSL)** | **1,488.07 MB (1.453 GB)** | **2,963.99 MB (2.895 GB)** | **36.2%** | **PASS (< 6.0 GB Operating Target)** |
| **TOTAL HOST RAM (WITH native Docker/WSL 3.34 MB)** | **1,491.41 MB (1.456 GB)** | **2,967.33 MB (2.898 GB)** | **36.2%** | **PASS (+5.10 GB Headroom below 8 GB)** |
| **CONTAINERIZED SIZING TOTAL (WITH 1.2 GB Linux VM)** | **2,688.07 MB (2.625 GB)** | **4,163.99 MB (4.066 GB)** | **50.8%** | **PASS (+3.93 GB Headroom below 8 GB)** |
| **HARD STACK CEILING** | **8,192.00 MB (8.00 GB)** | **8,192.00 MB (8.00 GB)** | **100.0%** | Hard budget limit |
| **MEASURED HEADROOM BUFFER (Stack)** | **+6,703.93 MB (+6.547 GB)** | **+5,228.01 MB (+5.105 GB)** | **63.8% Headroom** | **PASS** |

### 2. Retrieval, Grounding & Evaluation Metrics
- **Router Accuracy**: **100.0%** across all benchmark categories.
- **Answer Accuracy**: **95.4%** across 77 local benchmark questions.
- **Citation Validity Rate**: **100.0%** (all emitted citations strictly verified against evidence bundle).
- **Hallucination Rate on Unknown & Adversarial**: **0.0%** measured on local benchmark (answers are checked against cited evidence; zero fabricated claims observed on test set).
- **False Refusal Rate**: **0.0%** on valid in-scope queries.
- **Inference Latency**:
  - GPU: p50 = **2.979s**, p95 = **5.673s** (throughput: **13.9 - 15.2 tok/s**)
  - CPU: p50 = **10.490s**, p95 = **17.500s** (throughput: **18.5 - 22.6 tok/s**)
  - Fast-Path Rule/Cache: p50 = **0.050s** ($> 600\text{ tok/s}$)

---

## 🚀 Quickstart: Single-Command Execution

### Option A: Docker Compose (Recommended — Zero Host Python Setup)

Runs Ollama, FastAPI Backend, and Streamlit UI in isolated internal containers with strict memory limits (< 5.5 GB total):

```bash
# Start all services with one single command
docker compose up -d
```
- Streamlit UI: `http://localhost:8501`
- Backend API Docs: `http://localhost:8000/docs`
- Healthcheck Endpoint: `http://localhost:8000/api/v1/health`
- Warm-Up Readiness Endpoint: `http://localhost:8000/api/v1/ready`

> [!IMPORTANT]
> **Warm-Up Readiness for Evaluation Harnesses & Demos**:
> Evaluation harnesses, automated benchmarks, and live demo rehearsal scripts should poll `GET http://localhost:8000/api/v1/ready` before submitting queries. `/api/v1/ready` returns **HTTP 503** while background warm-up is in progress (loading offline embedder weights, opening ChromaDB vector store, establishing database pool, and warming Ollama model residency) and transitions to **HTTP 200** with `{"status": "ready", "warmup_seconds": ...}` once the stack is fully primed to respond with minimal latency.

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
| `ACCESS_MODE` | `security.access_mode` | `"open"` | Access control mode: `"open"` (demo mode) or `"strict"` (student RBAC isolation). |
| `SERVICE_TOKEN` | `security.service_token` | `""` (disabled) | Optional static bearer token required on `/ask` requests. |
| `DATABASE_URL` | `paths.db_path` | `"data/database/institution.db"` | Path to SQLite database file. |
| `OLLAMA_BASE_URL` | `models.ollama_base_url` | `"http://127.0.0.1:11434"` | Endpoint URL of local Ollama server. |
| `OLLAMA_TIMEOUT_SECONDS` | `models.ollama_timeout_seconds` | `60` | Maximum timeout before tripping circuit breaker. |
| `ABSTENTION_THRESHOLD` | `abstention.threshold` | `0.05` | Confidence cutoff below which system cleanly abstains. |
| `NL_TO_SQL_ENABLED` | `database.nl_to_sql.enabled` | `true` | Allows guarded natural language to SQL fallback for un-templated questions. |
| `HF_HUB_OFFLINE` | System Environment | `1` | Disables HuggingFace Hub network calls globally. |
| `TRANSFORMERS_OFFLINE` | System Environment | `1` | Enforces local transformers weights only. |
| `ANONYMIZED_TELEMETRY` | System Environment | `False` | Disables ChromaDB anonymized usage telemetry. |

Hardware is auto-detected at startup:
- `gpu_full`: NVIDIA GPU detected with $\ge 4.0\text{ GB}$ VRAM.
- `cpu_light`: Multi-core CPU with $\ge 8.0\text{ GB}$ system RAM.
- `low_ram`: Memory-constrained environment ($\le 6.0\text{ GB}$ RAM available).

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
```bash
curl -X POST "http://localhost:8000/api/v1/admin/reindex" \
     -H "Content-Type: application/json" \
     -H "X-User-Id: ADM001" \
     -d '{"force_rebuild": false}'
```

---

## 💻 API Examples with `curl`

### 1. Health Liveness Probe
```bash
curl -X GET "http://localhost:8000/api/v1/health/liveness"
```
**Response**:
```json
{"status": "alive", "uptime_seconds": 128.45, "version": "1.0.0"}
```

### 2. Warm-Up Readiness Probe (Poll before evaluation/demo runs)
```bash
curl -i -X GET "http://localhost:8000/api/v1/ready"
```
**Response (During Warm-Up - HTTP 503)**:
```http
HTTP/1.1 503 Service Unavailable
Retry-After: 1
Content-Type: application/json

{"status": "warming_up", "ready": false, "elapsed_seconds": 0.45, "components": {"database": "ok", "embedder": "pending", "vectorstore": "pending", "ollama": "pending"}}
```

**Response (Warm-Up Complete - HTTP 200)**:
```http
HTTP/1.1 200 OK
Content-Type: application/json

{"status": "ready", "ready": true, "warmup_seconds": 1.72, "components": {"database": "ok", "embedder": "ok", "vectorstore": "ok", "ollama": "ok (institution-qa)"}}
```

### 3. Health Readiness Probe
```bash
curl -X GET "http://localhost:8000/api/v1/health/readiness"
```
**Response**:
```json
{"status": "ready", "checks": {"database": "connected", "vectorstore": "ready", "ollama": "connected"}}
```

### 4. Ask Document Regulation Query
```bash
curl -X POST "http://localhost:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What is the minimum attendance requirement to write end-semester examinations?",
       "user_id": "STU001"
     }'
```
**Response**:
```json
{
  "answer": "The minimum attendance requirement to be eligible for end-semester examinations is 75% [attendance_policy_p1_c1].",
  "confidence": 0.85,
  "sources": [{"record_id": "attendance_policy_p1_c1", "source_type": "document"}]
}
```

### 4. Ask Relational Database Query (Student CGPA)
```bash
curl -X POST "http://localhost:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What is the CGPA of student STU001?",
       "user_id": "STU001"
     }'
```
**Response**:
```json
{
  "answer": "Student STU001 has a CGPA of 9.4 [student_by_id:row_1].",
  "confidence": 0.95,
  "sources": [{"record_id": "student_by_id:row_1", "source_type": "database"}]
}
```

### 5. Ask Placement Eligibility Query
```bash
curl -X POST "http://localhost:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "Is student STU001 eligible for Google campus recruitment drive?",
       "user_id": "STU001"
     }'
```

### 6. Submit User Feedback
```bash
curl -X POST "http://localhost:8000/api/v1/feedback" \
     -H "Content-Type: application/json" \
     -d '{
       "question": "What is the minimum attendance percentage?",
       "answer": "Minimum attendance is 75% [attendance_policy_p1_c1].",
       "user_id": "STU001",
       "rating": 5,
       "comments": "Accurate response with valid citation."
     }'
```

### 7. Check Ingestion Status (Admin)
```bash
curl -X GET "http://localhost:8000/api/v1/admin/ingestion-status" \
     -H "X-User-Id: ADM001"
```

---

## 🔧 Troubleshooting

| Issue / Error | Root Cause | Solution |
| :--- | :--- | :--- |
| **`OllamaConnectionError: Could not connect to Ollama at 127.0.0.1:11434`** | Local Ollama daemon is not running. | Run `ollama serve` in a background terminal, or execute `scripts/first_run.ps1` / `.sh`. |
| **`Address already in use: Port 8000 or 8501`** | A lingering uvicorn or streamlit process is bound to the port. | Terminate existing listeners: `Stop-Process -Name python` (PowerShell) or `fuser -k 8000/tcp` (Linux). |
| **`Vectorstore empty / 0 chunks retrieved`** | Ingestion has not been executed on the host. | Run `python scripts/ingest.py` or execute `scripts/first_run.ps1` / `.sh`. |
| **`Out of Memory (OOM) / Process Killed`** | Host RAM is constrained below 6.0 GB. | Set `PROFILE=low_ram` in `.env` to enforce 2,048 context window and 1 concurrent worker. |
| **`OperationalError: attempt to write a readonly database`** | A query attempted DDL/UPDATE mutations. | Expected security behavior: `institution.db` is strictly read-only (`mode=ro`). Data updates must be performed via administrative DB migration scripts. |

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

## 📚 Deliverables & Documentation Index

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
