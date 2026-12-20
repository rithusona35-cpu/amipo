# AMYPO PS7 — Emergency Competition Recovery Guide (Finals Day)

> **Golden Rule**: Never restart the laptop during competition demos unless hardware freezes. Recover individual services cleanly with PowerShell.

## 1. Quick Recovery Commands
- **Check all services**: `.\CHECK_AMYPO.ps1`
- **Clean start (Guest/Student/Staff mode)**: `.\START_AMYPO.ps1`
- **Clean start with Admin upload enabled**: `.\START_AMYPO.ps1 -EnableAdminDemo`
- **Clean stop (only AMYPO PIDs)**: `.\STOP_AMYPO.ps1`

## 2. Failure Scenarios & Exact Recovery
1. **Ollama unavailable (`127.0.0.1:11434`)**:
   ```powershell
   $env:OLLAMA_HOST="127.0.0.1:11434"; Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden
   ```
2. **Model missing (`institution-qa`)**:
   ```powershell
   ollama list
   # If missing and Modelfile exists locally: ollama create institution-qa -f models/Modelfile
   ```
3. **Backend not starting (`127.0.0.1:8000`)**:
   Check `$env:TEMP\amipo_runtime_logs\backend.stderr.log` and confirm `.venv-py311\Scripts\python.exe` exists.
4. **Frontend not starting (`127.0.0.1:8501`)**:
   Check `$env:TEMP\amipo_runtime_logs\frontend.stderr.log` and verify `ui/app.py` imports cleanly.
5. **Port already occupied (`8000` or `8501`)**:
   ```powershell
   Get-NetTCPConnection -LocalPort 8000,8501 -State Listen | Format-Table LocalPort, OwningProcess
   # Stop ONLY stale AMYPO python/uvicorn/streamlit PIDs if left over from an earlier rehearsal
   ```
6. **Database locked (`sqlite3.OperationalError`)**:
   Stop backend cleanly via `.\STOP_AMYPO.ps1`, wait 2 seconds, remove stale `-wal`/`-shm` only when no Python process holds `institution.db`, and run `.\START_AMYPO.ps1`.
7. **ChromaDB / Index reset to clean baseline**:
   Restore from verified pre-demo backup (`%TEMP%\amipo_v4_antigravity_closure\backup_pre_v4\`):
   ```powershell
   .\STOP_AMYPO.ps1
   Copy-Item "$env:TEMP\amipo_v4_antigravity_closure\backup_pre_v4\data_database_institution.db" "data\database\institution.db" -Force
   Copy-Item "$env:TEMP\amipo_v4_antigravity_closure\backup_pre_v4\data_processed_chunks.json" "data\processed\chunks.json" -Force
   Copy-Item "$env:TEMP\amipo_v4_antigravity_closure\backup_pre_v4\data_processed_ingestion_manifest.json" "data\processed\ingestion_manifest.json" -Force
   .\START_AMYPO.ps1
   ```
8. **Login failure / rate limit**:
   Provision fresh temporary demo password via `app.core.auth.set_local_user_password(...)` and reset rate limiter on backend restart.
9. **Unexpected HTTP 503 (Concurrency Guard)**:
   Wait 5–10 seconds for the active Ollama call to complete and retry; never disable the concurrency guard.
10. **Slow model response / GPU unavailable**:
    Verify `nvidia-smi`; if GPU is busy or unavailable, AMYPO falls back cleanly to CPU Ollama (expect ~8–15s per generation instead of ~2–4s).
11. **Failed dataset upload**:
    Confirm `ENABLE_ADMIN=true` (`.\START_AMYPO.ps1 -EnableAdminDemo`), verify logged in as `admin_user`, and ensure Excel files contain required `student_id` & `student_name` columns.
12. **Fallback Video**:
    If live hardware encounters an unrecoverable issue, open `docs/brief/amipo_ps7_live_showcase_demo.mp4` clearly labeled as historical pre-V4 backup footage (never claim prerecorded video is live).
