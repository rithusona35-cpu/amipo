# PowerShell wrapper to snapshot and reset demo state
$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path "$PSScriptRoot\.."
Set-Location $ProjectRoot

python scripts/reset_demo_state.py @args
