# ==============================================================================
# PS7: Vendor Pinned Wheels for 100% Offline Reproducible Builds (PowerShell)
# ==============================================================================
$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path "$PSScriptRoot\.."
$WheelsDir = Join-Path $ProjectRoot "wheels"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  VENDORED WHEELS GENERATOR FOR REPRODUCIBLE BUILDS" -ForegroundColor Cyan
Write-Host "=========================================================="

if (-not (Test-Path $WheelsDir)) {
    New-Item -ItemType Directory -Path $WheelsDir | Out-Null
}

Write-Host "Downloading pinned wheels into $WheelsDir..." -ForegroundColor Yellow
pip download --dest "$WheelsDir" --prefer-binary -r "$ProjectRoot\requirements.txt"

$WheelCount = (Get-ChildItem -Path "$WheelsDir\*.whl" -ErrorAction SilentlyContinue).Count
Write-Host "Successfully downloaded $WheelCount pinned wheels to wheels/" -ForegroundColor Green
Write-Host "Offline build can now run with: docker build -t local-qa ."
