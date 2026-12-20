<#
.SYNOPSIS
    Verifies AMYPO PS7 service readiness, local Ollama model presence, and database/index health.
#>
$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$AllOk = $true

Write-Host "=== AMYPO PS7 Readiness Check ===" -ForegroundColor Cyan

# 1. Ollama
try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    $models = @($tags.models | ForEach-Object { $_.name })
    $hasModel = ($models | Where-Object { $_ -like "institution-qa*" }).Count -gt 0
    if ($hasModel) {
        Write-Host "[OK] Ollama 127.0.0.1:11434 | Models: $($models -join ', ')" -ForegroundColor Green
    } else {
        Write-Host "[WARN] Ollama online but 'institution-qa' not found. Available: $($models -join ', ')" -ForegroundColor Yellow
        $AllOk = $false
    }
} catch {
    Write-Host "[FAIL] Ollama unreachable at http://127.0.0.1:11434" -ForegroundColor Red
    $AllOk = $false
}

# 2. Backend /ready & /health?deep=true
try {
    $rdy = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/ready" -TimeoutSec 3
    $hlth = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health?deep=true" -TimeoutSec 5
    Write-Host "[OK] Backend 127.0.0.1:8000 | ready=$($rdy.status) | health=$($hlth.status) | model=$($hlth.model) | profile=$($hlth.profile)" -ForegroundColor Green
} catch {
    Write-Host "[FAIL] Backend unreachable or not ready at http://127.0.0.1:8000" -ForegroundColor Red
    $AllOk = $false
}

# 3. Frontend
try {
    $ui = Invoke-WebRequest -Uri "http://127.0.0.1:8501/_stcore/health" -TimeoutSec 3 -UseBasicParsing
    Write-Host "[OK] Streamlit UI 127.0.0.1:8501 | HTTP $($ui.StatusCode)" -ForegroundColor Green
} catch {
    Write-Host "[FAIL] Streamlit UI unreachable at http://127.0.0.1:8501" -ForegroundColor Red
    $AllOk = $false
}

if (-not $AllOk) { exit 1 }
Write-Host "ALL CHECKS PASSED." -ForegroundColor Green
exit 0
