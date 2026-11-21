# AMIPO v1.0.0-final — Docker Build Recovery & Dependency Optimization Report

**Date:** November 7, 2026  
**Audited Base Commit:** `3bd933d`  
**Host Environment:** Windows 11 Home, Docker Desktop 4.98.0, Docker Engine 29.9.2, Compose v5.6.1, WSL2 Kernel 6.6.87.2  
**Host Hardware:** Intel Core i5-12450HX, 16 GB RAM, NVIDIA GeForce RTX 3050 Laptop GPU (6 GB VRAM)  
**Assigned Role:** Senior Docker, Python Packaging, PyTorch & WSL2 Reliability Engineer  

---

## 1. Root Cause Analysis of Build Failures

During the initial deployment attempts, Docker builds failed with `OSError: [Errno 5] Input/output error`, pip `ReadTimeoutError`, `rpc error: code = Unavailable, EOF`, and Docker Engine API HTTP 500 errors.

Our investigation uncovered three compounding physical root causes:

1. **Host Disk Exhaustion**:
   - The host `C:\` drive dropped below 0.7 GB free space.
   - The `$env:LOCALAPPDATA\pip\cache` directory contained **23,936 MB (23.94 GB)** of accumulated PyTorch CUDA and package wheels.
   - Concurrently, `.dockerignore` did not exclude `.venv-train/` (5.37 GB) and `training/` (3.05 GB). BuildKit attempted to stream 9.04 GB of build context to the daemon, saturating Windows disk space and causing WSL2 virtual disk allocations to fail with `SIGBUS` on `loop0`.
2. **PyTorch CUDA Package Bloat**:
   - Unconstrained resolution of `sentence-transformers==2.6.1` -> `torch>=1.11.0` caused pip to pull standard PyPI CUDA wheels (`torch-2.15.0+cu121`, `nvidia-cudnn-cu12`, `nvidia-cusparselt`, `nvidia-nccl`), totaling > 2.5 GB of unnecessary binary downloads.
   - OpenTelemetry backtracking: `chromadb==0.4.24` triggered open-ended resolver backtracking across dozens of OpenTelemetry versions.
3. **Runtime Dependency Gaps**:
   - `python-multipart` was absent from `requirements.txt`, causing FastAPI to raise `RuntimeError: Form data requires "python-multipart" to be installed` during startup of `app/api/admin.py`.
   - Host `data/chroma/chroma.sqlite3` had been touched by ChromaDB 0.5+ migrations (version 10, removing `collections.topic`), which was incompatible with pinned `chromadb==0.4.24`.
   - `data/documents` was mounted `:ro`, blocking startup self-check directory write testing.

---

## 2. Engineering Remediation & Optimization Steps

### A. Host Disk Reclamation & Build Context Reduction
- Purged Windows host pip cache via `python -m pip cache purge`, immediately releasing **23.94 GB** and restoring `C:\` free space to **22.75 GB**.
- Updated `.dockerignore` to exclude `.venv*`, `training/`, and host scratch files. Build context transferred dropped from **9.04 GB to 188 MB** (98% reduction).

### B. CPU-Only PyTorch & OpenTelemetry Constraints
- Created `docker/constraints.txt` pinning OpenTelemetry packages:
  ```text
  opentelemetry-api==1.22.0
  opentelemetry-sdk==1.22.0
  opentelemetry-proto==1.22.0
  opentelemetry-instrumentation-fastapi==0.43b0
  ```
- Configured `Dockerfile` multi-stage builder to pre-install CPU-only PyTorch from PyTorch's official wheel repository:
  ```dockerfile
  RUN pip install --no-cache-dir --default-timeout=120 --retries=5 \
      torch==2.2.2+cpu \
      --extra-index-url https://download.pytorch.org/whl/cpu
  ```
  This completely prevented the download of all NVIDIA CUDA packages.

### C. Dependency & Startup Self-Check Alignment
- Pinned `python-multipart==0.0.9` in `requirements.txt`.
- Re-indexed ChromaDB collection using `chromadb==0.4.24`, restoring `collections.topic` and passing vectorstore integrity check (58 chunks).
- Mounted `vectorstore_data` to `/app/data/chroma` and made `./data/documents:/app/data/documents` writable for admin uploads.
- Configured service DNS network aliases (`backend`, `ollama`, `ui`) on `internal_net` bridge network so services communicate seamlessly without relying on container name quirks.

---

## 3. Empirical Build Outcome

The clean build completed with exit code 0:
```text
Image amipo-ui Built
Image amipo-backend Built
Command exited with code 0.
```

Produced Images:
- `amipo-backend:latest` (ID: `4a02bb16d374`, 3.28 GB disk / 753 MB content)
- `amipo-ui:latest` (ID: `b0ddc54da4cf`, 3.28 GB disk / 753 MB content)
- `ollama/ollama:0.1.32` (ID: `c5018bf71b27`, 801 MB disk / 355 MB content)

Python Dependency Validation inside `amipo-backend:latest`:
- `torch`: `2.2.2+cpu` (`torch.cuda.is_available() == False`)
- `sentence-transformers`: `2.6.1`
- `chromadb`: `0.4.24`
- `numpy`: `1.26.4`
- `python-multipart`: `0.0.9`
- `pip check`: `No broken requirements found.`
- NVIDIA packages: `0 (None)`
