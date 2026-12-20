<#
.SYNOPSIS
    One-command startup script for AMYPO PS7 competition prototype (native Python 3.11 + Ollama).
.PARAMETER EnableAdminDemo
    Temporarily enables ENABLE_ADMIN=true in the launched backend/UI session for live admin upload demos.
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
$PidFile = Join-Path $env:TEMP "amipo_runtime_pids.json"
$LogDir = Join-Path $env:TEMP "amipo_runtime_logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

Write-Host "=== AMYPO PS7 Startup ===" -ForegroundColor Cyan

# 1. Verify required local runtime assets
$RequiredPaths = @(
    $PyExe,
    (Join-Path $RepoRoot "models\all-MiniLM-L6-v2"),
    (Join-Path $RepoRoot "data\database\institution.db"),
    (Join-Path $RepoRoot "data\chroma"),
    (Join-Path $RepoRoot "data\processed\chunks.json")
)
foreach ($p in $RequiredPaths) {
    if (-not (Test-Path $p)) {
        Write-Error "Missing required asset: $p"
        exit 1
    }
}

function Test-PortListening([int]$Port) {
    try {
        $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
        return $conn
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

$Tracked = @{ started_at = (Get-Date).ToString("o"); ollama_pid = $null; backend_pid = $null; frontend_pid = $null }

# 2. Check / start Ollama (11434)
if (Test-HttpOk "http://127.0.0.1:11434/api/tags") {
    Write-Host "[OK] Ollama already active on 127.0.0.1:11434" -ForegroundColor Green
} else {
    $p11434 = Test-PortListening 11434
    if ($p11434) {
        Write-Error "Port 11434 is occupied by PID $($p11434.OwningProcess) but Ollama API is not responding."
        exit 1
    }
    Write-Host "[..] Starting local Ollama daemon (127.0.0.1:11434)..."
    $env:OLLAMA_HOST = "127.0.0.1:11434"
    $olProc = Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden -PassThru
    $Tracked.ollama_pid = $olProc.Id
    $ready = $false
    for ($i = 0; $i -lt 20; $i++) {
        if (Test-HttpOk "http://127.0.0.1:11434/api/tags") { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { Write-Error "Ollama failed to become ready on 127.0.0.1:11434."; exit 1 }
    Write-Host "[OK] Ollama ready (PID $($olProc.Id))" -ForegroundColor Green
}

# 3. Check ports 8000 & 8501 for conflicts
if (Test-HttpOk "http://127.0.0.1:8000/api/v1/ready") {
    Write-Host "[OK] FastAPI backend already healthy on 127.0.0.1:8000" -ForegroundColor Green
} else {
    $p8000 = Test-PortListening 8000
    if ($p8000) {
        $pname = (Get-Process -Id $p8000.OwningProcess -ErrorAction SilentlyContinue).ProcessName
        Write-Error "Port 8000 is already occupied by '$pname' (PID $($p8000.OwningProcess)). Stop it or resolve conflict first."
        exit 1
    }
    $env:HF_HUB_OFFLINE = "1"
    $env:TRANSFORMERS_OFFLINE = "1"
    $env:HF_DATASETS_OFFLINE = "1"
    $env:ANONYMIZED_TELEMETRY = "False"
    $env:ACCESS_MODE = "strict"
    $env:ALLOW_DEMO_TOKENS = "false"
    $env:ENABLE_ADMIN = if ($EnableAdminDemo) { "true" } else { "false" }

    Write-Host "[..] Starting FastAPI backend on 127.0.0.1:8000 (ENABLE_ADMIN=$($env:ENABLE_ADMIN))..."
    $beOut = Join-Path $LogDir "backend.stdout.log"
    $beErr = Join-Path $LogDir "backend.stderr.log"
    $beProc = Start-Process -FilePath $PyExe -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory $RepoRoot -RedirectStandardOutput $beOut -RedirectStandardError $beErr -WindowStyle Hidden -PassThru
    $Tracked.backend_pid = $beProc.Id

    $beReady = $false
    for ($i = 0; $i -lt 60; $i++) {
        if (Test-HttpOk "http://127.0.0.1:8000/api/v1/ready") { $beReady = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $beReady) {
        Write-Error "Backend failed to reach readiness on 127.0.0.1:8000. Inspect $beErr"
        exit 1
    }
    Write-Host "[OK] Backend ready (PID $($beProc.Id))" -ForegroundColor Green
}

if (Test-HttpOk "http://127.0.0.1:8501/_stcore/health") {
    Write-Host "[OK] Streamlit UI already healthy on 127.0.0.1:8501" -ForegroundColor Green
} else {
    $p8501 = Test-PortListening 8501
    if ($p8501) {
        $pname = (Get-Process -Id $p8501.OwningProcess -ErrorAction SilentlyContinue).ProcessName
        Write-Error "Port 8501 is already occupied by '$pname' (PID $($p8501.OwningProcess)). Stop it or resolve conflict first."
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
Write-Host "AMYPO PS7 is LIVE:" -ForegroundColor Cyan
Write-Host "  Frontend : http://127.0.0.1:8501"
Write-Host "  Backend  : http://127.0.0.1:8000"
Write-Host "  Ollama   : http://127.0.0.1:11434"
Write-Host "  Admin    : ENABLE_ADMIN=$($env:ENABLE_ADMIN)"

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:8501" | Out-Null
}
