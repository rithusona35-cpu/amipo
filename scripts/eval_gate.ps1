# PowerShell Quality Gate Script for Windows
$ErrorActionPreference = "Stop"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " RUNNING EVALUATION QUALITY GATE" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$env:PYTHONPATH = "."
python evaluation/run_eval.py --gate

if ($LASTEXITCODE -ne 0) {
    Write-Host "`n[GATE REJECTED] Evaluation gate thresholds violated." -ForegroundColor Red
    exit 1
} else {
    Write-Host "`n[GATE APPROVED] All evaluation quality thresholds passed!" -ForegroundColor Green
    exit 0
}
