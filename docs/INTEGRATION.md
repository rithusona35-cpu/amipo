# AMYPO Platform Integration & Developer Guide (Step E6)

> **Audience**: Platform Engineers, Backend Developers, and DevOps Integrators.  
> **Target Outcome**: An unfamiliar developer can successfully call, configure, extend, and deploy this Question-Answering module as a standalone service using this document alone.  
> **Key Architecture Guarantee**: **100% Offline & Private**. Zero external API keys or cloud dependencies are required. All embeddings, vector operations, relational queries, and LLM inferences execute strictly on-premise.

---

## 1. Standalone Service Architecture

The system operates as an independent microservice exposing a RESTful HTTP interface at base path `/api/v1`.

```mermaid
flowchart TD
    Client["AMYPO Platform / Frontend Client"] -->|HTTP / JSON| Middleware["FastAPI Gateway (Port 8000)"]
    
    subgraph Gateway ["Gateway & Security Layer"]
        Middleware --> RequestID["Request ID Tracing (X-Request-ID)"]
        RequestID --> CORS["CORS Origin Filter"]
        CORS --> Auth["Optional Service Token (SERVICE_TOKEN)"]
    end
    
    Auth --> Router["Intent & Keyword Router (app/core/router.py)"]
    
    subgraph ExecutionPaths ["Execution Paths"]
        Router -->|Out-of-Scope / Attacks| ShortCircuit["Deterministic Refusal (< 1ms)"]
        Router -->|Relational Queries| SQLModule["SQL Engine & Templates (app/database/)"]
        Router -->|Policy Queries| RetrModule["Hybrid Retrieval (BM25 + ChromaDB)"]
        Router -->|Cross-Modal Queries| HybridModule["Hybrid Cross-Reference"]
    end
    
    SQLModule --> SQLiteDB[("SQLite: institution.db\n(or External via schema_mapping)")]
    RetrModule --> VectorStore[("Persistent ChromaDB\n(all-MiniLM-L6-v2)")]
    
    RetrModule --> Grounding["Prompt Boundary Delimiters\n<untrusted_document_evidence>"]
    HybridModule --> Grounding
    
    Grounding --> OllamaLLM["Local Ollama Daemon (Port 11434)\n(Model: institution-qa / phi3:mini)"]
    
    OllamaLLM --> Validator["Post-Hoc Grounding Validator\n(app/grounding/validator.py)"]
    Validator --> AbstentionCheck{"Confidence < 0.05?"}
    AbstentionCheck -->|Yes| AbstainResp["Clean Abstention Notice"]
    AbstentionCheck -->|No| FinalResp["Contract-Valid AskResponse"]
    
    SQLModule --> Composer["Deterministic Answer Composer"]
    Composer --> FinalResp
```

### Component Boundaries
- **FastAPI HTTP API Server**: Default port `8000`. Handles requests, access control, concurrency protection, and rate limiting.
- **Local Ollama Daemon**: Default port `11434`. Runs the local quantized LLM (`institution-qa` or `phi3:mini`).
- **Relational Store**: Embedded SQLite (`data/database/institution.db`) or enterprise RDBMS mapped via `config/schema_mapping.yaml`.
- **Vector & Sparse Store**: Embedded persistent ChromaDB (`vectorstore/`) + in-memory BM25 index over 500-token chunks.

---

## 2. Required Resources, Ports & Hardware Profiles

| Resource | Minimum (CPU-Only Mode) | Recommended (GPU Accelerated) |
| :--- | :--- | :--- |
| **Operating System** | Linux (Ubuntu 20.04+), Windows 10/11, macOS (Apple Silicon) | Linux or Windows with NVIDIA CUDA |
| **CPU** | 4 physical cores | 4+ physical cores |
| **System RAM** | 8.0 GB RAM (Peak stack RSS: ~2.89 GB) | 8.0 GB RAM (Peak stack RSS: ~1.45 GB) |
| **GPU / VRAM** | Not required (`PROFILE=CPU`) | NVIDIA GPU with $\ge 4.0\text{ GB}$ VRAM |
| **Disk Space** | 5.0 GB free SSD space for models and vector store | 5.0 GB free SSD space |
| **Network Ports** | `8000` (FastAPI), `11434` (Ollama) | `8000` (FastAPI), `11434` (Ollama) |

### Benchmark Latency & Memory Footprint

| Metric | CPU-Only Profile | GPU Accelerated Profile |
| :--- | :---: | :---: |
| **Deterministic SQL Latency (p50)** | **0.02s** | **0.02s** |
| **Document QA Latency (p50)** | **7.80s** | **3.65s** |
| **Out-of-Scope Refusal (p50)** | **0.001s** (< 1ms) | **0.001s** (< 1ms) |
| **Peak Memory under 20-client Burst** | **2.89 GB** | **1.45 GB** |
| **10-Minute Soak Test Stability** | 0 crashes, 0 memory leaks | 0 crashes, 0 memory leaks |

---

## 3. Configuration & Environment Variables

All settings can be configured via environment variables or [`config/settings.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/settings.yaml):

| Environment Variable | YAML Setting Equivalent | Default Value | Description |
| :--- | :--- | :---: | :--- |
| `PORT` | `app.port` | `8000` | HTTP port for the FastAPI web server. |
| `HOST` | `app.host` | `"0.0.0.0"` | Bind address for the HTTP server. |
| `ACCESS_MODE` | `security.access_mode` | `"open"` | Access control mode: `"open"` (open demo) or `"strict"` (role-based student isolation). |
| `SERVICE_TOKEN` | `security.service_token` | `""` (disabled) | Optional static bearer token required on all `/ask` requests. Disabled by default. |
| `CORS_ORIGINS` | `api.cors_origins` | `localhost:3000, 127.0.0.1:3000` | Comma-separated list of allowed web frontend origins. |
| `LOG_LEVEL` | `app.log_level` | `"INFO"` | Logging verbosity: `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `LOG_FORMAT` | `app.log_format` | `"text"` | Log output format: `"text"` (standard human-readable) or `"json"` (structured ELK format). |
| `DATABASE_URL` | `paths.db_path` | `"data/database/institution.db"` | Path to SQLite database file or database connection URI. |
| `OLLAMA_BASE_URL` | `models.ollama_base_url` | `"http://localhost:11434"` | Endpoint URL of local Ollama server. |
| `OLLAMA_TIMEOUT_SECONDS` | `models.ollama_timeout_seconds` | `60` | Maximum timeout before tripping circuit breaker. |
| `ABSTENTION_THRESHOLD` | `abstention.threshold` | `0.05` | Confidence cutoff below which system cleanly abstains. |
| `NL_TO_SQL_ENABLED` | `database.nl_to_sql.enabled` | `true` | Allows guarded natural language to SQL fallback for un-templated questions. |

---

## 4. Data Folders Structure & Lifecycle

```
data/
├── documents/               <-- Drop institutional PDFs, TXTs, CSVs, and MD files here
│   ├── attendance_policy.pdf
│   ├── exam_policy.pdf
│   ├── hostel_policy.pdf
│   └── placement_policy.pdf
├── database/                <-- Relational SQLite database
│   ├── institution.db       <-- Master database (students, attendance, grades, schedules, companies)
│   ├── students.csv         <-- Seed data
│   └── schedules.csv
└── processed/               <-- Auto-generated ingestion metadata & indexes
    ├── chunks.json          <-- Text chunks with token counts & document references
    └── ingestion_manifest.json <-- SHA-256 digests and document version tracking
vectorstore/                 <-- Persistent ChromaDB SQLite + HNSW embeddings directory
```

### What `data_version` Means
The `ingestion_manifest.json` tracks a monotonically increasing integer `data_version`. Every time files are added, modified, or reindexed:
1. `data_version` increments by 1.
2. In-memory question caches (`NormalizedQuestionCache`) are immediately invalidated.
3. This guarantees that stale answers are never returned after institutional policy updates.

---

## 5. Pointing at an External Database via `config/schema_mapping.yaml`

To connect AMYPO to an existing institutional database without altering pipeline code, edit [`config/schema_mapping.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/schema_mapping.yaml):

```yaml
version: "1.0.0"

database:
  dialect: "sqlite"  # "sqlite", "postgresql", or "mysql"
  connection_env_var: "DATABASE_URL"

tables:
  students:
    table_name: "custom_student_profiles"
    columns:
      student_id: "roll_number"
      name: "full_name"
      department: "dept_code"
      cgpa: "cumulative_gpa"
      standing_arrears: "current_backlogs"
      status: "enrollment_status"

  schedules:
    table_name: "timetable_slots"
    columns:
      course_code: "subject_id"
      course_name: "subject_title"
      day_of_week: "weekday"
      time_slot: "slot_time"
      room: "classroom"
      instructor: "faculty_name"
```

The SQL query templates and composer adapt their column resolution dynamically to these mappings.

---

## 6. Data Refresh & Reindexing

### Manual Command Line Refresh
Run the reindexing CLI utility:
```bash
# Incremental reindex (only hashes changed/new files; takes < 0.5s):
python scripts/reindex.py

# Force full re-embedding (purges ChromaDB and re-chunks from scratch):
python scripts/reindex.py --force-full

# Point at custom directory:
python scripts/reindex.py --directory /path/to/policies --db /path/to/institution.db
```

### Programmatic Admin API Refresh
Send an authenticated HTTP POST request:
```bash
curl -X POST "http://localhost:8000/api/v1/admin/reindex" \
     -H "Content-Type: application/json" \
     -H "X-User-Id: admin_user" \
     -d '{"force_rebuild": false}'
```

---

## 7. Sizing & Scaling for Larger Datasets

If expanding the institutional corpus beyond 10,000 document pages or 50,000 student records:

1. **Chunk Size & Overlap (`config/settings.yaml`)**:
   - For detailed policy manuals, maintain `chunk_size: 500` with `chunk_overlap: 80`.
   - Set `performance.max_document_chunks: 3` to keep prompt token consumption within $\le 1,200$ tokens.
2. **ChromaDB HNSW Index Tuning**:
   - Chroma persists index graph files in `vectorstore/`. For $> 100,000$ chunks, allocate $\ge 4\text{ GB}$ RAM to the embedding process.
3. **Concurrency Limiting**:
   - `concurrency_limit: 2` (GPU) or `1` (CPU) prevents out-of-memory crashes by load-shedding excessive concurrent requests with clean HTTP 503 rather than crashing the operating system.

---

## 8. Extension Guide: Adding New Capabilities

### 8.1 How to Add a New SQL Query Template
1. **Define the template function in [`app/database/query_templates.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/database/query_templates.py)**:
   ```python
   def query_student_fee_status(student_id: str, user_context: Optional[UserContext] = None) -> TemplateQueryResult:
       check_template_access("student_fee_status", user_context, target_student_id=student_id)
       sql = "SELECT student_id, tuition_due, scholarship_amount FROM fees WHERE student_id = ?;"
       # Execute via execute_template_query(...)
   ```
2. **Register in `TEMPLATE_REGISTRY`**:
   Add `"student_fee_status": query_student_fee_status` to `TEMPLATE_REGISTRY` in `query_templates.py`.
3. **Add deterministic answer formatting in [`app/core/composer.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/core/composer.py)**:
   Add a block for `if tmpl == "student_fee_status": ...` producing citations and formatted output.

### 8.2 How to Add a New Placement Criterion
1. Open [`app/database/query_templates.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/database/query_templates.py) in `query_company_eligibility_check()`.
2. Add your business check (e.g., maximum allowable arrears or graduation year):
   ```python
   max_arrears_allowed = comp_row.get("max_arrears", 0)
   arrears_met = (student_arrears <= max_arrears_allowed)
   is_eligible = cgpa_met and dept_met and arrears_met
   ```
3. Update `reason` string to report the exact failing criterion without ambiguity.

### 8.3 How to Add a New Document Format (e.g. `.docx`)
1. In [`app/ingestion/pdf_loader.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/ingestion/pdf_loader.py), import `python-docx`.
2. Add an extraction branch:
   ```python
   if ext == ".docx":
       doc = docx.Document(file_path)
       text = "\n".join([p.text for p in doc.paragraphs if p.text.strip()])
   ```
3. Add `".docx"` to `ALLOWED_EXTENSIONS` in `app/api/admin.py` and `app/ingestion/incremental.py`.

### 8.4 How to Add a New Router Intent
1. Open [`config/router_examples.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/router_examples.yaml).
2. Add regular expression patterns under `database_patterns`, `document_patterns`, or `adversarial_patterns`.
3. Add 3-5 labeled few-shot examples under `labeled_examples` for the semantic embedding fallback classifier.

---

## 9. Quickstart Client Code Examples

### cURL
```bash
curl -X POST "http://localhost:8000/api/v1/ask" \
     -H "Content-Type: application/json" \
     -H "X-User-Id: student_aarav" \
     -d '{
       "question": "What is the minimum attendance required to write examinations?",
       "user_id": "student_aarav"
     }'
```

### Python (`requests`)
```python
import requests

response = requests.post(
    "http://localhost:8000/api/v1/ask",
    json={
        "question": "What is the CGPA of student STU001?",
        "user_id": "staff_user"
    },
    headers={"X-User-Id": "staff_user"}
)
data = response.json()
print("Answer:", data["answer"])
print("Confidence:", data["confidence"])
print("Sources:", [s["record_id"] for s in data["sources"]])
```

### JavaScript / Node.js (`fetch`)
```javascript
const res = await fetch("http://localhost:8000/api/v1/ask", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-User-Id": "student_aarav"
  },
  body: JSON.stringify({
    question: "What are the rules regarding visitor hours in university hostels?",
    user_id: "student_aarav"
  })
});
const data = await res.json();
console.log(data.answer);
```

### Postman Collection
Import [`docs/postman_collection.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/postman_collection.json) into Postman. It provides pre-configured requests with variables for `baseUrl`, `adminUserId`, and `serviceToken`.

---

## 10. Service Token Security (Optional Local Auth)

By default, the service operates in open local mode (no authentication tokens required). If deploying behind an API Gateway or exposing across a local institutional subnet:

1. Set `SERVICE_TOKEN="amypo-secret-production-token"` in the service environment.
2. Clients must provide this token via either:
   - Header: `Authorization: Bearer amypo-secret-production-token`
   - Header: `X-Service-Token: amypo-secret-production-token`
3. Health check endpoints (`/api/v1/health/liveness`, `/api/v1/health/readiness`) remain accessible without a token so container orchestrators can monitor service health.
4. Requests with invalid or missing tokens receive HTTP 401 Unauthorized (`{"detail": "Unauthorized: Invalid or missing service token."}`).
5. **No Third-Party Services**: No external license servers, clouds, or SaaS APIs are ever contacted.
