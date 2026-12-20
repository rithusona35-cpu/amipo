<#
.SYNOPSIS
    Verifies AMYPO PS7 CPU-only deployment readiness, cpu_only profile, zero GPU offload, and RAM usage.
#>
$ErrorActionPreference = "Continue"
$AllOk = $true

Write-Host "=== AMYPO PS7 CPU-Only Readiness Check ===" -ForegroundColor Cyan

# 1. Ollama & model presence
try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    $models = @($tags.models | ForEach-Object { $_.name })
    $hasModel = ($models | Where-Object { $_ -like "institution-qa*" }).Count -gt 0
    if ($hasModel) {
        Write-Host "[OK] Ollama 127.0.0.1:11434 | Models: $($models -join ', ')" -ForegroundColor Green
    } else {
        Write-Host "[WARN] Ollama online but 'institution-qa' missing." -ForegroundColor Yellow
        $AllOk = $false
    }
    $psOut = (ollama ps 2>&1) | Out-String
    Write-Host "[INFO] ollama ps:`n$($psOut.Trim())"
    if ($psOut -match "GPU") {
        Write-Host "[FAIL] Ollama reports GPU allocation! Stop GPU Ollama and run .\START_AMYPO_CPU.ps1" -ForegroundColor Red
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
    if ($hlth.profile -eq "cpu_only" -or $hlth.profile -eq "cpu_light" -or $hlth.profile -eq "low_ram") {
        Write-Host "[OK] Backend 127.0.0.1:8000 | ready=$($rdy.status) | health=$($hlth.status) | profile=$($hlth.profile) | gpu=$($hlth.gpu)" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Backend is running profile='$($hlth.profile)' (expected cpu_only)." -ForegroundColor Red
        $AllOk = $false
    }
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

# 4. RAM & GPU snapshot
$os = Get-CimInstance Win32_OperatingSystem
Write-Host ("[INFO] Host RAM: {0} GiB free / {1} GiB total" -f [math]::Round($os.FreePhysicalMemory/1MB,2), [math]::Round($os.TotalVisibleMemorySize/1MB,2))
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $nv = nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv,noheader 2>$null
    Write-Host "[INFO] NVIDIA GPU: $nv"
}

if (-not $AllOk) { exit 1 }
Write-Host "ALL CPU-ONLY CHECKS PASSED." -ForegroundColor Green
exit 0
