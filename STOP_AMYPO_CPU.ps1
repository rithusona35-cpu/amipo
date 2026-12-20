<#
.SYNOPSIS
    Stops ONLY AMYPO PS7 CPU-only processes explicitly tracked by START_AMYPO_CPU.ps1.
#>
$ErrorActionPreference = "Continue"
$PidFile = Join-Path $env:TEMP "amipo_runtime_pids_cpu.json"

if (-not (Test-Path $PidFile)) {
    Write-Host "No tracked AMYPO CPU-only PID file found at $PidFile. Nothing to stop." -ForegroundColor Yellow
    exit 0
}

$Tracked = Get-Content $PidFile -Raw | ConvertFrom-Json
foreach ($key in @("frontend_pid", "backend_pid", "ollama_pid")) {
    $procId = $Tracked.$key
    if ($procId) {
        $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($p) {
            Write-Host "Stopping $key (PID $procId, $($p.ProcessName))..."
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        }
    }
}
Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "[OK] AMYPO CPU-only tracked services stopped." -ForegroundColor Green
