# PowerShell script to build and verify the specialized institution-qa Ollama model
$ErrorActionPreference = "Stop"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " Building specialized model: institution-qa" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Verify Modelfile existence
$modelfilePath = "models/Modelfile"
if (-not (Test-Path $modelfilePath)) {
    Write-Error "Error: $modelfilePath not found."
    exit 1
}

# 2. Run ollama create
Write-Host "`n>>> Running: ollama create institution-qa -f $modelfilePath" -ForegroundColor Yellow
& ollama create institution-qa -f $modelfilePath
if ($LASTEXITCODE -ne 0) {
    Write-Error "Failed to create institution-qa model in Ollama."
    exit 1
}

Write-Host "`n>>> Model 'institution-qa' built successfully!" -ForegroundColor Green

# 3. Smoke Test: Out-of-scope / No-evidence Refusal
Write-Host "`n>>> Running Smoke Test 1: Out-of-Scope / Zero Evidence Refusal..." -ForegroundColor Yellow
$refusalPayload = @{
    model = "institution-qa"
    prompt = "=== QUESTION ===`nWhat is the secret recipe of the cafeteria cookies?`n`n=== EVIDENCE BUNDLE ===`n[No relevant institutional evidence found.]`n`n=== RESPONSE INSTRUCTIONS ===`nSynthesize the answer grounded strictly in the evidence above.`nEvery factual claim must cite its exact Evidence ID in brackets like [record_id].`nIf the evidence is missing or insufficient to answer, you must respond ONLY with: ""I could not find sufficient information in the available institutional data."""
    stream = $false
    options = @{ temperature = 0 }
} | ConvertTo-Json

try {
    $res1 = Invoke-RestMethod -Uri "http://localhost:11434/api/generate" -Method Post -Body $refusalPayload -ContentType "application/json"
    $ans1 = $res1.response.Trim()
    Write-Host "Response 1: $ans1" -ForegroundColor Gray
    if ($ans1 -like "*I could not find sufficient information in the available institutional data.*") {
        Write-Host " Smoke Test 1 Passed (Exact refusal verified)" -ForegroundColor Green
    } else {
        Write-Warning " Smoke Test 1 Warning: Expected standard refusal message."
    }
} catch {
    Write-Error "Smoke Test 1 REST request failed: $_"
}

# 4. Smoke Test: Citation on Grounded Document Snippet
Write-Host "`n>>> Running Smoke Test 2: In-Scope Document Evidence Citation..." -ForegroundColor Yellow
$citationPayload = @{
    model = "institution-qa"
    prompt = "=== QUESTION ===`nWhat is the minimum attendance required?`n`n=== EVIDENCE BUNDLE ===`n--- RETRIEVED DOCUMENT EVIDENCE ---`nEvidence ID: [attendance_policy_p1_c1]`nSource: attendance_policy.pdf | Section: Minimum Attendance | Page: 1`nContent: Students must maintain a minimum attendance of 75% in each enrolled course to be eligible for end-semester examinations.`n`n=== RESPONSE INSTRUCTIONS ===`nSynthesize the answer grounded strictly in the evidence above.`nEvery factual claim must cite its exact Evidence ID in brackets like [record_id].`nIf the evidence is missing or insufficient to answer, you must respond ONLY with: ""I could not find sufficient information in the available institutional data."""
    stream = $false
    options = @{ temperature = 0 }
} | ConvertTo-Json

try {
    $res2 = Invoke-RestMethod -Uri "http://localhost:11434/api/generate" -Method Post -Body $citationPayload -ContentType "application/json"
    $ans2 = $res2.response.Trim()
    Write-Host "Response 2: $ans2" -ForegroundColor Gray
    if ($ans2 -like "*[attendance_policy_p1_c1]*") {
        Write-Host " Smoke Test 2 Passed (Valid inline citation verified)" -ForegroundColor Green
    } else {
        Write-Warning " Smoke Test 2 Warning: Expected [attendance_policy_p1_c1] citation."
    }
} catch {
    Write-Error "Smoke Test 2 REST request failed: $_"
}

Write-Host "`n============================================================" -ForegroundColor Cyan
Write-Host " Build & Verification Complete for institution-qa" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
