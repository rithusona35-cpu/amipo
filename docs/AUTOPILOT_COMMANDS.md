# Institutional QA System - Autopilot Operations Runbook

> **Standard Operating Procedures**: Start, stop, restart, and health-check commands for all services.  
> **Platform Support**: Native Windows PowerShell and Linux / macOS Bash.  
> **Air-Gap Policy**: All services bind exclusively to `127.0.0.1` (never `0.0.0.0` or external WAN).

---

## 1. Ollama Inference Daemon

### A. Windows (PowerShell)
- **Start (Foreground)**:
  ```powershell
  ollama serve
  ```
- **Start (Background)**:
  ```powershell
  Start-Process -NoNewWindow ollama -ArgumentList "serve"
  ```
- **Stop**:
  ```powershell
  Stop-Process -Name "ollama" -Force -ErrorAction SilentlyContinue
  ```
- **Restart**:
  ```powershell
  Stop-Process -Name "ollama" -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
  Start-Process -NoNewWindow ollama -ArgumentList "serve"
  ```
- **Health-Check**:
  ```powershell
  Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method Get
  ```

---

### B. Linux / macOS (Bash)
- **Start (Foreground)**:
  ```bash
  ollama serve
  ```
- **Start (Background)**:
  ```bash
  nohup ollama serve > /dev/null 2>&1 &
  ```
- **Stop**:
  ```bash
  pkill -f "ollama serve" || true
  ```
- **Restart**:
  ```bash
  pkill -f "ollama serve" || true
  sleep 1
  nohup ollama serve > /dev/null 2>&1 &
  ```
- **Health-Check**:
  ```bash
  curl -s -f http://127.0.0.1:11434/api/tags
  ```

---

## 2. FastAPI Backend Service

Default port: `8000`. Supports dynamic model switching via `LLM_MODEL` and runtime offload profiles via `HARDWARE_PROFILE` (`gpu_full`, `gpu_partial`, `cpu_light`, `low_ram`).

### A. Windows (PowerShell)
- **Start (Default Configuration)**:
  ```powershell
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```
- **Start with Model & Profile Overrides**:
  ```powershell
  $env:LLM_MODEL="institution-qa"
  $env:HARDWARE_PROFILE="gpu_full"
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```
- **Start (Background)**:
  ```powershell
  Start-Process python -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -NoNewWindow
  ```
- **Stop**:
  ```powershell
  Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  ```
- **Restart**:
  ```powershell
  Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  Start-Sleep -Seconds 1
  Start-Process python -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -NoNewWindow
  ```
- **Health-Check**:
  ```powershell
  Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health" -Method Get
  ```

---

### B. Linux / macOS (Bash)
- **Start (Default Configuration)**:
  ```bash
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```
- **Start with Model & Profile Overrides**:
  ```bash
  LLM_MODEL="institution-qa" HARDWARE_PROFILE="gpu_full" python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```
- **Start (Background)**:
  ```bash
  LLM_MODEL="institution-qa" HARDWARE_PROFILE="gpu_full" nohup python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > backend.log 2>&1 &
  ```
- **Stop**:
  ```bash
  fuser -k 8000/tcp || pkill -f "uvicorn app.main:app" || true
  ```
- **Restart**:
  ```bash
  fuser -k 8000/tcp || pkill -f "uvicorn app.main:app" || true
  sleep 1
  LLM_MODEL="institution-qa" HARDWARE_PROFILE="gpu_full" nohup python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > backend.log 2>&1 &
  ```
- **Health-Check**:
  ```bash
  curl -s -f http://127.0.0.1:8000/api/v1/health
  ```

---

## 3. Streamlit User Interface

Default port: `8501`.

### A. Windows (PowerShell)
- **Start (Foreground)**:
  ```powershell
  streamlit run ui/app.py --server.port 8501 --server.address 127.0.0.1
  ```
- **Start (Background / Headless)**:
  ```powershell
  Start-Process streamlit -ArgumentList "run ui/app.py --server.port 8501 --server.address 127.0.0.1 --server.headless true" -NoNewWindow
  ```
- **Stop**:
  ```powershell
  Get-NetTCPConnection -LocalPort 8501 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  ```
- **Restart**:
  ```powershell
  Get-NetTCPConnection -LocalPort 8501 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  Start-Sleep -Seconds 1
  Start-Process streamlit -ArgumentList "run ui/app.py --server.port 8501 --server.address 127.0.0.1 --server.headless true" -NoNewWindow
  ```
- **Health-Check**:
  ```powershell
  Invoke-RestMethod -Uri "http://127.0.0.1:8501/_stcore/health" -Method Get
  ```

---

### B. Linux / macOS (Bash)
- **Start (Foreground)**:
  ```bash
  streamlit run ui/app.py --server.port 8501 --server.address 127.0.0.1
  ```
- **Start (Background / Headless)**:
  ```bash
  nohup streamlit run ui/app.py --server.port 8501 --server.address 127.0.0.1 --server.headless true > ui.log 2>&1 &
  ```
- **Stop**:
  ```bash
  fuser -k 8501/tcp || pkill -f "streamlit run ui/app.py" || true
  ```
- **Restart**:
  ```bash
  fuser -k 8501/tcp || pkill -f "streamlit run ui/app.py" || true
  sleep 1
  nohup streamlit run ui/app.py --server.port 8501 --server.address 127.0.0.1 --server.headless true > ui.log 2>&1 &
  ```
- **Health-Check**:
  ```bash
  curl -s -f http://127.0.0.1:8501/_stcore/health
  ```

---

## 4. Docker One-Command Alternative

If deploying containerized on host machine with pre-built images:
```bash
# Start all services (Backend on 8000, UI on 8501)
docker compose up -d

# Check health & status
docker compose ps
curl -f http://127.0.0.1:8000/api/v1/health

# Stop all services
docker compose down
```

---

## 5. Verification & Integrity Commands

Run these to verify repository health, air-gap status, and regression locks:
```bash
# 1. Integrity Guard (validates SHA-256 baseline and anti-hardcoding rules)
python scripts/guard.py

# 2. Master Verification Harness (Section 14, Regressions, Offline, Probe)
python scripts/check_all.py --probe

# 3. Step Safety-Net Characterization Tests
pytest tests/test_characterization.py -v

# 4. Export Corpus Validation
python scripts/export_corpus.py
```
