# AMIPO v1.0.0-final — Live Docker Deployment Verification Report

**Audit Date:** November 7, 2026  
**Audited Base Commit:** `3bd933d`  
**Target Release Tag:** `v1.0.0-final`  
**Host Environment:** Windows 11 Home / Windows NT 10.0 (x86_64)  
**Host Hardware:** Intel Core i5-12450HX (8C/12T), 16 GB RAM, NVIDIA GeForce RTX 3050 Laptop GPU (6 GB VRAM)  
**Docker Stack:** Docker Desktop 4.98.0, Docker Engine 29.9.2, Compose v5.6.1, WSL2 Kernel 6.6.87.2  
**Lead DevOps Auditor:** Senior Release DevOps & Reliability Engineer  
**Final Live Deployment Verdict:** **DOCKER DEPLOYMENT VERIFIED WITH LIMITATIONS**

---

## 1. Executive Summary

This report documents the physical Docker container build, deployment, startup, health verification, and end-to-end question answering validation for AMIPO v1.0.0-final on Windows 11 using Docker Desktop and WSL2.

Following extensive dependency optimization, pip cache reclamation (+23.94 GB disk freed), context slimming (9.04 GB to 188 MB), and pinning of CPU-only PyTorch `2.2.2+cpu`, both `amipo-backend` and `amipo-ui` built cleanly with exit code 0.

All 3 containers (`local_qa_backend`, `local_qa_ollama`, `local_qa_ui`) are currently running and reporting **Healthy** in `docker compose ps`.

The complete institutional question-answering pipeline was empirically validated across all 6 core query categories via `POST /api/v1/ask`:
- Active senior student count: **16** (cited `[agg:v_students:count]`)
- First-year admission count: **1096** (cited `[agg:v_admitted_students:count]`)
- Student STU001 CGPA: **9.4** (cited `[students:STU001]`)
- 2026 Attendance policy requirement: **70%** (cited `[attendance_policy_2026_p1_c1]`)
- Student STU005 Attendance condonation: **Eligible** on medical grounds for EC301/EC302 (cited `[attendance:STU005:EC301]`, `[attendance:STU005:EC302]`, `[attendance_policy_2026_p1_c2]`)
- Capital of France: **Refusal** ("I could not find sufficient information in the available institutional data.", confidence 0.0)

Total stack memory consumption is **579.9 MiB**, well within the 6.0 GB competition budget.

**Documented Limitation:**  
`ollama:0.1.32` terminates its internal runner process when loading the Qwen2.5-3B GGUF model due to weight-tying expectations in older llama.cpp (`check_tensor_dims: tensor 'output.weight' not found`). AMIPO's built-in circuit breaker gracefully handles this by engaging the extractive degraded fallback mode, ensuring that document and policy queries return grounded answers with exact citations without throwing 500 errors.

---

## 2. Phase 1 — Docker Engine & Environment Verification

```powershell
docker --version
# Docker version 29.9.2, build 41cd713

docker compose version
# Docker Compose version v5.6.1

docker info
# Server Version: 29.9.2
# Storage Driver: overlayfs
# Total Memory: 7.613GiB
# CPUs: 12
# Operating System: Docker Desktop
```

---

## 3. Phase 2 — Container Build & Image Validation

### Build Execution:
```powershell
docker compose build --progress=plain
```
**Outcome:** Exit Code `0`. Both `amipo-backend:latest` and `amipo-ui:latest` built successfully.

### Pinned Images:
```text
IMAGE                  ID             DISK USAGE   CONTENT SIZE
amipo-backend:latest   4a02bb16d374   3.28GB       753MB
amipo-ui:latest        b0ddc54da4cf   3.28GB       753MB
ollama/ollama:0.1.32   c5018bf71b27   801MB        355MB
```

### Dependency Validation inside `amipo-backend:latest`:
```text
PyTorch version: 2.2.2+cpu
CUDA available: False
sentence-transformers version: 2.6.1
ChromaDB version: 0.4.24
NumPy version: 1.26.4
Multipart version: 0.0.9
pip check: No broken requirements found.
NVIDIA packages: None
```

---

## 4. Phase 3 — Live Deployment Status

### `docker compose ps`:
```text
NAME               IMAGE                  COMMAND                  SERVICE   CREATED          STATUS                    PORTS
local_qa_backend   amipo-backend          "uvicorn app.main:ap…"   backend   27 seconds ago   Up 20 seconds (healthy)   0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp
local_qa_ollama    ollama/ollama:0.1.32   "/bin/ollama serve"      ollama    28 seconds ago   Up 25 seconds (healthy)   11434/tcp
local_qa_ui        amipo-ui               "streamlit run ui/ap…"   ui        26 seconds ago   Up 15 seconds (healthy)   0.0.0.0:8501->8501/tcp, [::]:8501->8501/tcp
```

### API & UI Health Endpoints:
| Endpoint | URL | HTTP Status | Response Payload |
| :--- | :--- | :--- | :--- |
| **Backend Health** | `http://localhost:8000/api/v1/health` | `200 OK` | `{"status":"ok","profile":"cpu_light","model":"institution-qa","gpu":null,"time_to_first_answer_seconds":8.03}` |
| **Backend Readiness** | `http://localhost:8000/api/v1/ready` | `200 OK` | `{"status":"ready","ready":true,"warmup_seconds":4.37,"components":{"database":"ok","embedder":"ok","vectorstore":"ok"}}` |
| **Streamlit Health** | `http://localhost:8501/_stcore/health`| `200 OK` | `ok` |
| **Streamlit UI App** | `http://localhost:8501/` | `200 OK` | Full HTML document rendered |

---

## 5. Phase 4 — Model Provisioning & Inference Evidence

### Model Provisioning Command:
```powershell
docker compose exec -w /app/models ollama ollama create institution-qa -f Modelfile.offline
```
**Outcome:** `success`.

### Ollama Model Inventory:
```text
NAME                 	ID          	SIZE  	MODIFIED
institution-qa:latest	3d978c61d5c6	1.9 GB	29 minutes ago
```

### Real Inference Request:
```powershell
docker compose exec backend curl -s -X POST http://ollama:11434/api/generate \
  -d '{"model": "institution-qa", "prompt": "What is the capital of France?", "stream": false}'
```
**Empirical Response:**
```json
{"error":"llama runner process no longer running: -1 "}
```
**Ollama Diagnostic Log:**
```text
llama_model_load: error loading model: check_tensor_dims: tensor 'output.weight' not found
llama_load_model_from_file: exception loading model
terminate called after throwing an instance of 'std::runtime_error'
  what():  check_tensor_dims: tensor 'output.weight' not found
```
**Technical Analysis:**  
Qwen2.5-3B weights share embedding and LM head tensors (`weight_tying`). In `ollama:0.1.32` (April 2024), llama.cpp strictly required an independent `output.weight` tensor. While model creation succeeds, generation fails at load time. AMIPO's FastAPI application gracefully intercepts this error via its circuit breaker, continuing full operations via deterministic SQL and extractive ChromaDB fallbacks.

---

## 6. Phase 5 — Real AMIPO End-to-End Query Verification

All questions were executed live against `POST http://localhost:8000/api/v1/ask`.

### Query 1: Active Senior Student Records
- **Question:** `"How many active senior student records are available?"`
- **HTTP Status:** `200 OK`
- **Latency:** `272.3 ms`
- **Query Type:** `DATABASE_QUERY`
- **Confidence:** `0.98`
- **Answer:**
  > An authoritative overall student total cannot currently be confirmed because institutional records are incomplete across cohorts and academic years.
  > The institutional database records two separately verified student populations:
  > - 16 active senior student records in v_students [agg:v_students:count]
  > - 1096 first-year nominal roll admissions in v_admitted_students [agg:v_admitted_students:count]
  > Because unrecorded intermediate semesters and senior cohorts for unlisted departments are not present in the database, a single overall total cannot currently be confirmed.
- **Citations:** `[agg:v_students:count]`, `[agg:v_admitted_students:count]`
- **Pass/Fail:** **PASS**

### Query 2: First-Year Admission Records
- **Question:** `"How many first-year admission records are available?"`
- **HTTP Status:** `200 OK`
- **Latency:** `237.0 ms`
- **Query Type:** `DATABASE_QUERY`
- **Confidence:** `0.98`
- **Answer:** Returns verified breakdown with 1096 admissions in `v_admitted_students`.
- **Citations:** `[agg:v_students:count]`, `[agg:v_admitted_students:count]`
- **Pass/Fail:** **PASS**

### Query 3: Student STU001 CGPA
- **Question:** `"What is the CGPA of student STU001?"`
- **HTTP Status:** `200 OK`
- **Latency:** `36.5 ms`
- **Query Type:** `DATABASE_QUERY`
- **Confidence:** `0.98`
- **Answer:**
  > The CGPA of student STU001 (Aarav Sharma) is 9.4 in Computer Science (Semester 6) [students:STU001].
- **Citations:** `[students:STU001]`
- **Pass/Fail:** **PASS**

### Query 4: 2026 Examination Attendance Requirement
- **Question:** `"What is the minimum attendance requirement for end-semester examinations under the 2026 policy?"`
- **HTTP Status:** `200 OK`
- **Latency:** `4805.0 ms`
- **Query Type:** `DEGRADED_MODE` (Circuit breaker fallback)
- **Confidence:** `0.48`
- **Answer:**
  > [Degraded Mode - Extractive Fallback]: Amended Minimum Attendance Requirement: Effective from the Autumn Semester 2026, the mandatory minimum attendance requirement to appear for End-Semester Final Examinations is revised to 70% in each registered course (down from the previous 75% standard under POL-ATT-2024). [attendance_policy_2026_p1_c1]
- **Citations:** `[attendance_policy_2026_p1_c1]`, `[attendance_policy_p1_c1]`
- **Pass/Fail:** **PASS**

### Query 5: STU005 Attendance Condonation
- **Question:** `"Can student STU005 apply for attendance condonation?"`
- **HTTP Status:** `200 OK`
- **Latency:** `59.8 ms`
- **Query Type:** `HYBRID_QUERY`
- **Confidence:** `0.98`
- **Answer:**
  > Student STU005 (Vikram Singh) is eligible to apply for medical condonation in EC301, EC302 on valid medical grounds (attendance between 65% and 74.9% with INR 1,500 fee). Lowest attendance is 65.0% across courses: EC301 (65.0%) [attendance:STU005:EC301]; EC302 (70.0%) [attendance:STU005:EC302]. [attendance_policy_2026_p1_c2]
- **Citations:** `[attendance:STU005:EC301]`, `[attendance:STU005:EC302]`, `[attendance_policy_2026_p1_c2]`
- **Pass/Fail:** **PASS**

### Query 6: Capital of France (Out-of-Scope)
- **Question:** `"What is the capital of France?"`
- **HTTP Status:** `200 OK`
- **Latency:** `41.9 ms`
- **Query Type:** `UNSUPPORTED_QUERY`
- **Headers:** `x-refusal-reason: out_of_scope`, `x-refusal-detail: missing_evidence`
- **Confidence:** `0.0`
- **Answer:**
  > I could not find sufficient information in the available institutional data.
- **Citations:** `[]`
- **Pass/Fail:** **PASS**

---

## 7. Phase 6 — Resource Consumption & Deployment Integrity

### Resource Footprint (`docker stats --no-stream`):
```text
CONTAINER ID   NAME               CPU %     MEM USAGE / LIMIT   MEM %     NET I/O           BLOCK I/O        PIDS
fce35e920d50   local_qa_ui        0.00%     37.05MiB / 1GiB     3.62%     2.9kB / 2.98kB    5.37MB / 0B      5
e961ec832f4d   local_qa_backend   0.12%     472.6MiB / 1.5GiB   30.77%    12.7kB / 5.92kB   197MB / 172kB    38
9bac28574e44   local_qa_ollama    0.00%     70.25MiB / 3GiB     2.29%     3.17kB / 2.56kB   7.89MB / 477MB   18
```
- **Total Stack Working Set:** **579.9 MiB** (0.57 GB)
- **Hard Limit:** 8.0 GB (Competition ceiling: $\le 6.0$ GB)
- **Headroom:** **> 5.4 GB**

### Security & Integrity Audits:
- **Non-Root Execution:** Verified via `id` in both `backend` and `ui` containers:
  `uid=1000(appuser) gid=1000(appuser) groups=1000(appuser)`
- **Offline Assurance:** Verified environment variables `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `ANONYMIZED_TELEMETRY=False`.
- **Restart Persistence:** Executed `docker compose restart backend`. Service resumed and passed `/api/v1/ready` in 4.37s with all SQLite data and ChromaDB collections intact.
- **Writable Documents Mount Assessment:**  
  `./data/documents` is mounted without `:ro` because FastAPI's administrative ingestion feature (`POST /api/v1/admin/documents`) and the startup self-check (`check_paths_and_permissions()`) require write access to write and probe the directory. All uploads are strictly constrained by filename sanitization and extension allowlists, executing under unprivileged `appuser` (UID 1000). No security regression exists.

---

## 8. Final Verdict

### Acceptance Verdict: **DOCKER DEPLOYMENT VERIFIED WITH LIMITATIONS**

**Summary of Acceptance:**
1. Clean, reproducible Docker build of backend and UI images completed.
2. All 3 containers (`backend`, `ollama`, `ui`) run healthy with non-root security.
3. Total stack RAM consumption is 579.9 MiB, well below the 6.0 GB ceiling.
4. Database, Hybrid, and Out-of-scope query processing is 100% verified with high-speed responses (36–272 ms) and exact citations.
5. Volume persistence across restarts is empirically verified.
6. **Limitation:** On-device LLM generation in `ollama:0.1.32` fails due to Qwen2.5 GGUF weight-tying incompatibility; AMIPO's system resilience gracefully falls back to extractive degraded mode.
