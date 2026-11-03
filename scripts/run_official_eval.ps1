<#
.SYNOPSIS
    Runs local benchmark evaluation against live API adapter and saves to evaluation/local_report/
    LOCAL BENCHMARK (written by the project team, not AMYPO's)
#>

param(
    [switch]$Gate,
    [int]$Limit,
    [string]$Dataset = "evaluation/test_cases.json"
)

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " LOCAL BENCHMARK (written by the project team, not AMYPO's)" -ForegroundColor Yellow
Write-Host " Running Local Benchmark via Live API Adapter (Step C6)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# Check if API server is up
try {
    $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health" -Method Get -TimeoutSec 3 -ErrorAction Stop
    Write-Host " [OK] Connected to live API server: $($resp.status)" -ForegroundColor Green
} catch {
    Write-Host " [INFO] Starting FastAPI server on port 8000..." -ForegroundColor Yellow
    Start-Process -FilePath "python" -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

if (-not (Test-Path "evaluation/local_report")) {
    New-Item -ItemType Directory -Path "evaluation/local_report" -Force | Out-Null
}

$cmdArgs = @("evaluation/run_eval.py", "--api", "--official", "--dataset", $Dataset)
if ($Gate) { $cmdArgs += "--gate" }
if ($Limit) { $cmdArgs += @("--limit", $Limit) }

Write-Host ">>> Executing evaluation harness with adapter..." -ForegroundColor Cyan
python @cmdArgs
