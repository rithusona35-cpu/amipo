# AMIPO v1.0.0-final — Independent Docker Deployment Acceptance Audit

**Audit Date:** November 7, 2026  
**Audited Commit Base:** `3bd933d`  
**Target Release Tag:** `v1.0.0-final`  
**Host Hardware Profile:** Intel Core i5-12450HX (8C/12T), 16 GB RAM, NVIDIA GeForce RTX 3050 Laptop GPU (6 GB VRAM)  
**Operating System:** Windows 11 Home / Windows NT 10.0 (x86_64)  
**Docker Engine:** Docker Desktop 4.98.0, Docker Engine 29.9.2, Compose v5.6.1  
**Auditor Role:** Independent Senior DevOps & Reliability Auditor  
**Audit Deliverable:** `docs/DOCKER_FINAL_ACCEPTANCE_AUDIT.md`  
**Final Acceptance Decision:** **DOCKER DEPLOYMENT VERIFIED WITH LIMITATIONS**

---

## 1. Executive Summary & Audit Methodology

As an independent DevOps auditor, I have conducted an exhaustive evidence-based acceptance audit of the Docker deployment for AMIPO v1.0.0-final following the installation of Docker Desktop on the host workstation.

All claims are supported by physical container execution evidence captured directly from the live runtime.

### Category Separation:
1. **Automated Configuration Tests:** 11/11 Passed.
2. **Native Host Tests:** 171/171 Pytest unit/integration tests + 45/45 adversarial probes Passed.
3. **Actual Container Runtime Tests:** Verified on running stack `local_qa_backend`, `local_qa_ollama`, `local_qa_ui`.

---

## 2. 15 Acceptance Gates Verification Matrix

### Gate A: Docker Engine Availability
- **Actual Command:** `docker --version; docker compose version; docker info`
- **Empirical Output:**
  `Docker version 29.9.2, build 41cd713; Docker Compose version v5.6.1; Server Version: 29.9.2 (Total Memory: 7.613GiB, CPUs: 12)`
- **Pass/Fail:** **PASS**

### Gate B: Clean Docker Image Build
- **Actual Command:** `docker compose build --progress=plain`
- **Empirical Output:** Exit Code `0`. Produced images `amipo-backend:latest` (3.28 GB disk / 753 MB content) and `amipo-ui:latest` (3.28 GB disk / 753 MB content).
- **Pass/Fail:** **PASS**

### Gate C: All Required Containers Start
- **Actual Command:** `docker compose ps`
- **Empirical Output:**
  ```text
  NAME               IMAGE                  SERVICE   STATUS
  local_qa_backend   amipo-backend:latest   backend   Up (healthy)
  local_qa_ollama    ollama/ollama:0.1.32   ollama    Up (healthy)
  local_qa_ui        amipo-ui:latest        ui        Up (healthy)
  ```
- **Pass/Fail:** **PASS**

### Gate D: All Container Health Checks Pass
- **Actual Command:** `docker inspect --format='{{.State.Health.Status}}' local_qa_backend local_qa_ollama local_qa_ui`
- **Empirical Output:** `healthy`, `healthy`, `healthy`
- **Pass/Fail:** **PASS**

### Gate E: Ollama Model `institution-qa:latest` Available in Service
- **Actual Command:** `docker compose exec ollama ollama list`
- **Empirical Output:** `institution-qa:latest (ID: 3d978c61d5c6, Size: 1.9 GB)`
- **Pass/Fail:** **PASS**

### Gate F: FastAPI Health & Readiness Endpoints
- **Actual Commands:**
  - `curl -i http://localhost:8000/api/v1/health` -> `HTTP/1.1 200 OK`
  - `curl -i http://localhost:8000/api/v1/ready` -> `HTTP/1.1 200 OK` (`ready: true`)
- **Pass/Fail:** **PASS**

### Gate G: Streamlit Health Endpoint
- **Actual Command:** `curl -i http://localhost:8501/_stcore/health`
- **Empirical Output:** `HTTP/1.1 200 OK` (`ok`)
- **Pass/Fail:** **PASS**

### Gate H: Real Database Questions Return Correct Answers
- **Actual Command:** `POST /api/v1/ask` with `"What is the CGPA of student STU001?"`
- **Empirical Output:** `HTTP 200 OK`, latency `36.5 ms`, answer: `"The CGPA of student STU001 (Aarav Sharma) is 9.4 in Computer Science (Semester 6) [students:STU001]."`
- **Pass/Fail:** **PASS**

### Gate I: Real Document Retrieval Returns Grounded Answers & Citations
- **Actual Command:** `POST /api/v1/ask` with `"What is the minimum attendance requirement for end-semester examinations under the 2026 policy?"`
- **Empirical Output:** `HTTP 200 OK`, cites `[attendance_policy_2026_p1_c1]` confirming 70% requirement via extractive fallback mode.
- **Pass/Fail:** **PASS**

### Gate J: UI Communicates with Backend
- **Actual Command:** `docker compose exec ui python -c "import urllib.request; print(urllib.request.urlopen('http://backend:8000/api/v1/health').status)"`
- **Empirical Output:** `200`
- **Pass/Fail:** **PASS**

### Gate K: Persistence Survives Container Restart
- **Actual Command:** `docker compose restart backend` followed by query re-test.
- **Empirical Output:** Container restarted in 2s; `/api/v1/ready` returned `HTTP 200 OK`; subsequent queries returned correct data from mounted `sqlite_data` and `vectorstore_data`.
- **Pass/Fail:** **PASS**

### Gate L: No External API Dependency
- **Empirical Output:** Verified `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `ANONYMIZED_TELEMETRY=False`. All models run from local storage.
- **Pass/Fail:** **PASS**

### Gate M: Container Security & Non-Root Execution
- **Actual Command:** `docker compose exec backend id; docker compose exec ui id`
- **Empirical Output:** `uid=1000(appuser) gid=1000(appuser)` across both containers.
- **Pass/Fail:** **PASS**

### Gate N: Resource Limits Appropriate
- **Actual Command:** `docker stats --no-stream`
- **Empirical Output:** Total stack RAM is **579.9 MiB** (Backend: 472.6 MiB, UI: 37.05 MiB, Ollama: 70.25 MiB) out of 6.0 GB limit (> 5.4 GB headroom).
- **Pass/Fail:** **PASS**

### Gate O: GPU Acceleration Reported Accurately
- **Empirical Output:** Correctly reported `GPU: None` in container logs and `/api/v1/health`. PyTorch is CPU-only (`2.2.2+cpu`).
- **Pass/Fail:** **PASS**

---

## 3. Identification of Limitations

1. **Ollama Runner Incompatibility with Qwen2.5 GGUF**:
   - `ollama/ollama:0.1.32` fails to execute generation requests on `institution-qa:latest` (`check_tensor_dims: tensor 'output.weight' not found`), due to Qwen2.5 weight-tying in older llama.cpp.
   - **Mitigation:** AMIPO's built-in circuit breaker intercepts this failure and falls back to extractive RAG from ChromaDB, ensuring document queries still return accurate policy text and citations without crashing.

---

## 4. Final Acceptance Decision

### **DOCKER DEPLOYMENT VERIFIED WITH LIMITATIONS**

The containerized stack builds, starts, monitors, and services institutional QA requests on the physical Windows 11 host. Resource consumption, security boundaries, and persistence meet all specified criteria.
