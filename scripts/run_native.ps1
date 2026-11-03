# ==============================================================================
# PS7: Native (Non-Docker) Host Execution Script (PowerShell)
# ==============================================================================
# Step C9 Alternative Path: Runs the entire offline stack directly on the host
# with minimal memory overhead and zero container virtualization.
# ==============================================================================
$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path "$PSScriptRoot\.."
Set-Location $ProjectRoot

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  NATIVE HOST STACK RUNNER (OFFLINE, ZERO-DOCKER)" -ForegroundColor Cyan
Write-Host "=========================================================="

# 1. Enforce strict offline execution
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"
$env:ANONYMIZED_TELEMETRY = "False"
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = "false"

# 2. Check Ollama reachability on localhost:11434
Write-Host "[1/3] Checking local Ollama daemon..." -ForegroundColor Yellow
try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 -ErrorAction Stop
    Write-Host "      Ollama daemon is active on http://127.0.0.1:11434" -ForegroundColor Green
} catch {
    Write-Host "      WARNING: Ollama daemon is not responding!" -ForegroundColor Red
    Write-Host "      To start Ollama with single-model RAM protection, run in a separate terminal:" -ForegroundColor Yellow
    Write-Host '      $env:OLLAMA_MAX_LOADED_MODELS="1"; $env:OLLAMA_KEEP_ALIVE="5m"; ollama serve' -ForegroundColor White
    Write-Host ""
}

# 3. Ensure database and vectorstore are initialized
Write-Host "[2/3] Checking database initialization..." -ForegroundColor Yellow
if (-not (Test-Path "$ProjectRoot\data\database\institution.db")) {
    Write-Host "      Initializing SQLite database..." -ForegroundColor Yellow
    python -m app.database.init_db
}
Write-Host "      Database is ready." -ForegroundColor Green

# 4. Start services
Write-Host "[3/3] Launching local FastAPI backend and Streamlit UI..." -ForegroundColor Yellow
Write-Host "      FastAPI API  : http://127.0.0.1:8000" -ForegroundColor Cyan
Write-Host "      Streamlit UI : http://127.0.0.1:8501" -ForegroundColor Cyan
Write-Host "      Press Ctrl+C to terminate both services." -ForegroundColor Gray
Write-Host ""

$BackendProcess = Start-Process python -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -PassThru -NoNewWindow
Start-Sleep -Seconds 2

try {
    streamlit run ui/app.py --server.port 8501 --server.address 127.0.0.1
} finally {
    Write-Host "`nStopping backend process (PID $($BackendProcess.Id))..." -ForegroundColor Yellow
    Stop-Process -Id $BackendProcess.Id -Force -ErrorAction SilentlyContinue
}
