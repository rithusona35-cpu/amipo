<#
.SYNOPSIS
    Strict CPU-only, low-memory startup script for AMYPO PS7 (zero NVIDIA/iGPU offload).
.PARAMETER EnableAdminDemo
    Temporarily enables ENABLE_ADMIN=true in the launched backend session for live admin upload demos.
.PARAMETER NoBrowser
    Skip launching the default web browser after services become ready.
#>
param(
    [switch]$EnableAdminDemo,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

$PyExe = Join-Path $RepoRoot ".venv-py311\Scripts\python.exe"
$PidFile = Join-Path $env:TEMP "amipo_runtime_pids_cpu.json"
$LogDir = Join-Path $env:TEMP "amipo_runtime_logs_cpu"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

Write-Host "=== AMYPO PS7 CPU-Only Low-Memory Startup ===" -ForegroundColor Cyan

# 1. Check host RAM availability
$os = Get-CimInstance Win32_OperatingSystem
$totalRamGiB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
$freeRamGiB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
Write-Host "[INFO] Host RAM: $freeRamGiB GiB free / $totalRamGiB GiB total"
if ($freeRamGiB -lt 4.5) {
    Write-Host "[WARN] Less than 4.5 GiB physical RAM is currently free. Close unused apps/tabs to reduce paging during CPU LLM inference." -ForegroundColor Yellow
}

# 2. Verify required local runtime assets
$RequiredPaths = @(
    $PyExe,
    (Join-Path $RepoRoot "models\all-MiniLM-L6-v2"),
    (Join-Path $RepoRoot "data\database\institution.db"),
    (Join-Path $RepoRoot "data\chroma"),
    (Join-Path $RepoRoot "data\processed\chunks.json"),
    (Join-Path $RepoRoot "config\hardware_profiles.yaml")
)
foreach ($p in $RequiredPaths) {
    if (-not (Test-Path $p)) {
        Write-Error "Missing required asset: $p"
        exit 1
    }
}

function Test-PortListening([int]$Port) {
    try {
        return Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    } catch {
        return $null
    }
}

function Test-HttpOk([string]$Url) {
    try {
        $r = Invoke-WebRequest -Uri $Url -TimeoutSec 2 -UseBasicParsing
        return ($r.StatusCode -eq 200)
    } catch {
        return $false
    }
}

# Strict CPU-only environment (process-scoped; never modifies drivers or system settings)
$env:CUDA_VISIBLE_DEVICES = "-1"
$env:GGML_VK_VISIBLE_DEVICES = "-1"
$env:OLLAMA_VULKAN = "0"
$env:OLLAMA_NUM_PARALLEL = "1"
$env:OLLAMA_MAX_LOADED_MODELS = "1"
$env:OLLAMA_CONTEXT_LENGTH = "4096"
$env:OLLAMA_KEEP_ALIVE = "5m"
$env:OLLAMA_HOST = "127.0.0.1:11434"
$env:FORCE_CPU = "true"
$env:HARDWARE_PROFILE = "cpu_only"
$env:EMBEDDING_DEVICE = "cpu"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"
$env:ANONYMIZED_TELEMETRY = "False"
$env:ACCESS_MODE = "strict"
$env:ALLOW_DEMO_TOKENS = "false"
$env:ENABLE_ADMIN = if ($EnableAdminDemo) { "true" } else { "false" }

$Tracked = @{ mode = "cpu_only"; started_at = (Get-Date).ToString("o"); ollama_pid = $null; backend_pid = $null; frontend_pid = $null }

# 3. Ensure Ollama is running in CPU-only mode
if (Test-HttpOk "http://127.0.0.1:11434/api/tags") {
    Write-Host "[WARN] Ollama is already running on 127.0.0.1:11434. Verify with CHECK_AMYPO_CPU.ps1 that it was started in CPU-only mode." -ForegroundColor Yellow
} else {
    $p11434 = Test-PortListening 11434
    if ($p11434) {
        Write-Error "Port 11434 is occupied by PID $($p11434.OwningProcess). Stop GPU Ollama first with STOP_AMYPO.ps1."
        exit 1
    }
    Write-Host "[..] Starting CPU-only Ollama daemon (127.0.0.1:11434)..."
    $olProc = Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden -PassThru
    $Tracked.ollama_pid = $olProc.Id
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if (Test-HttpOk "http://127.0.0.1:11434/api/tags") { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { Write-Error "CPU-only Ollama failed to become ready on 127.0.0.1:11434."; exit 1 }
    Write-Host "[OK] CPU-only Ollama ready (PID $($olProc.Id))" -ForegroundColor Green
}

# Verify local institution-qa model exists
try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 4
    $hasModel = (@($tags.models | ForEach-Object { $_.name }) | Where-Object { $_ -like "institution-qa*" }).Count -gt 0
    if (-not $hasModel) {
        Write-Error "Local model 'institution-qa' not found in Ollama. Available: $(($tags.models | ForEach-Object { $_.name }) -join ', ')"
        exit 1
    }
} catch {
    Write-Error "Failed to query Ollama model tags: $($_.Exception.Message)"
    exit 1
}

# 4. Start FastAPI backend with cpu_only profile and 1 worker
if (Test-HttpOk "http://127.0.0.1:8000/api/v1/ready") {
    Write-Host "[OK] FastAPI backend already healthy on 127.0.0.1:8000 (verify profile=cpu_only with CHECK_AMYPO_CPU.ps1)." -ForegroundColor Yellow
} else {
    $p8000 = Test-PortListening 8000
    if ($p8000) {
        $pname = (Get-Process -Id $p8000.OwningProcess -ErrorAction SilentlyContinue).ProcessName
        Write-Error "Port 8000 is already occupied by '$pname' (PID $($p8000.OwningProcess)). Stop GPU mode first."
        exit 1
    }
    Write-Host "[..] Starting FastAPI backend (profile=cpu_only, workers=1, ENABLE_ADMIN=$($env:ENABLE_ADMIN))..."
    $beOut = Join-Path $LogDir "backend.stdout.log"
    $beErr = Join-Path $LogDir "backend.stderr.log"
    $beProc = Start-Process -FilePath $PyExe -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1" -WorkingDirectory $RepoRoot -RedirectStandardOutput $beOut -RedirectStandardError $beErr -WindowStyle Hidden -PassThru
    $Tracked.backend_pid = $beProc.Id

    $beReady = $false
    for ($i = 0; $i -lt 90; $i++) {
        if (Test-HttpOk "http://127.0.0.1:8000/api/v1/ready") { $beReady = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $beReady) {
        Write-Error "CPU-only backend failed to reach readiness on 127.0.0.1:8000. Inspect $beErr"
        exit 1
    }
    Write-Host "[OK] Backend ready (PID $($beProc.Id))" -ForegroundColor Green
}

# 5. Start Streamlit frontend
if (Test-HttpOk "http://127.0.0.1:8501/_stcore/health") {
    Write-Host "[OK] Streamlit UI already healthy on 127.0.0.1:8501" -ForegroundColor Green
} else {
    $p8501 = Test-PortListening 8501
    if ($p8501) {
        $pname = (Get-Process -Id $p8501.OwningProcess -ErrorAction SilentlyContinue).ProcessName
        Write-Error "Port 8501 is already occupied by '$pname' (PID $($p8501.OwningProcess)). Stop it first."
        exit 1
    }
    Write-Host "[..] Starting Streamlit frontend on 127.0.0.1:8501..."
    $feOut = Join-Path $LogDir "frontend.stdout.log"
    $feErr = Join-Path $LogDir "frontend.stderr.log"
    $feProc = Start-Process -FilePath $PyExe -ArgumentList "-m streamlit run ui/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true" -WorkingDirectory $RepoRoot -RedirectStandardOutput $feOut -RedirectStandardError $feErr -WindowStyle Hidden -PassThru
    $Tracked.frontend_pid = $feProc.Id

    $feReady = $false
    for ($i = 0; $i -lt 45; $i++) {
        if (Test-HttpOk "http://127.0.0.1:8501/_stcore/health") { $feReady = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $feReady) {
        Write-Error "Streamlit failed to become healthy on 127.0.0.1:8501. Inspect $feErr"
        exit 1
    }
    Write-Host "[OK] Streamlit UI ready (PID $($feProc.Id))" -ForegroundColor Green
}

$Tracked | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8
Write-Host ""
Write-Host "AMYPO PS7 CPU-ONLY is LIVE:" -ForegroundColor Cyan
Write-Host "  Frontend : http://127.0.0.1:8501"
Write-Host "  Backend  : http://127.0.0.1:8000 (profile=cpu_only, gpu=null)"
Write-Host "  Ollama   : http://127.0.0.1:11434 (CUDA_VISIBLE_DEVICES=-1, OLLAMA_VULKAN=0, ctx=4096, keep_alive=5m)"
Write-Host "  Note     : Expect ~45-65s per uncached Document LLM answer on CPU; SQL/DB answers remain <0.5s."
Write-Host "  Switch to GPU: .\STOP_AMYPO_CPU.ps1 ; .\START_AMYPO.ps1"

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:8501" | Out-Null
}
