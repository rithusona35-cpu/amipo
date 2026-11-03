# ==============================================================================
# PS7: Step C9 - Offline Verification Script (PowerShell)
# ==============================================================================
$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path "$PSScriptRoot\.."

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  STEP C9: PROVE FULLY OFFLINE, ZERO API, UNDER 8 GB" -ForegroundColor Cyan
Write-Host "=========================================================="

$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"
$env:ANONYMIZED_TELEMETRY = "False"

# 1. Audit active listening sockets
Write-Host "[1/4] Auditing system network sockets..." -ForegroundColor Yellow
Get-NetTCPConnection -State Listen | Select-Object -First 10 LocalAddress, LocalPort | Format-Table -AutoSize

# 2. Check Ollama reachability on localhost:11434
Write-Host "`n[2/4] Verifying Ollama reachability on localhost:11434..." -ForegroundColor Yellow
try {
    $res = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 -ErrorAction Stop
    Write-Host "Ollama daemon verified reachable locally on port 11434." -ForegroundColor Green
} catch {
    Write-Host "WARNING: Local Ollama daemon not responding at http://127.0.0.1:11434: $_" -ForegroundColor Yellow
}

# 3. Launch python offline harness with socket monitoring
Write-Host "`n[3/4] Launching socket-monitored verification harness..." -ForegroundColor Yellow
python "$PSScriptRoot\verify_offline.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Verification failed with exit code $LASTEXITCODE" -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "`n[4/4] Final offline status confirmation:" -ForegroundColor Yellow
Write-Host "SUCCESS: verify_offline completed with 0 external network calls." -ForegroundColor Green
