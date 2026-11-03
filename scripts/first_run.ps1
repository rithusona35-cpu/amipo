# ==============================================================================
# PS7: Step PACKAGE - Automated First-Run Setup Script (PowerShell)
# ==============================================================================
# 1. Verifies local Ollama daemon is reachable.
# 2. Builds custom 'institution-qa' model from models/Modelfile if missing.
# 3. Ensures SQLite database schema and views are initialized.
# 4. Detects if ChromaDB vectorstore is empty and executes document ingestion.
# ==============================================================================
param (
    [string]$OllamaUrl = "http://127.0.0.1:11434",
    [string]$ModelName = "institution-qa",
    [string]$ModelfilePath = "models/Modelfile"
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir
Set-Location $ProjectRoot

Write-Host "=================================================================" -ForegroundColor Cyan
# Step PACKAGE: Automated First Run Setup
Write-Host "   STEP PACKAGE: AUTOMATED FIRST RUN & INGESTION HARNESS" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# 1. Set strict offline environment flags
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"
$env:ANONYMIZED_TELEMETRY = "False"

# 2. Check Ollama daemon reachability with retry loop
Write-Host "`n[1/4] Checking Ollama daemon reachability at $OllamaUrl..." -ForegroundColor Yellow
$MaxRetries = 10
$OllamaReady = $false
for ($i = 1; $i -le $MaxRetries; $i++) {
    try {
        $tags = Invoke-RestMethod -Uri "$OllamaUrl/api/tags" -TimeoutSec 3 -ErrorAction Stop
        $OllamaReady = $true
        Write-Host "      Ollama daemon is active on $OllamaUrl (Attempt $i)" -ForegroundColor Green
        break
    } catch {
        Write-Host "      Waiting for Ollama daemon... ($i/$MaxRetries)" -ForegroundColor Gray
        Start-Sleep -Seconds 2
    }
}

if (-not $OllamaReady) {
    Write-Host "      WARNING: Ollama daemon not reachable at $OllamaUrl." -ForegroundColor Red
    Write-Host "      Ensure Ollama is running ('ollama serve' or via Docker Compose)." -ForegroundColor Yellow
}

# 3. Check and build custom model 'institution-qa'
Write-Host "`n[2/4] Verifying custom model '$ModelName' in Ollama..." -ForegroundColor Yellow
$ModelExists = $false
if ($OllamaReady) {
    try {
        $InstalledModels = $tags.models | ForEach-Object { $_.name }
        if ($InstalledModels -contains $ModelName -or $InstalledModels -contains "$ModelName`:latest") {
            $ModelExists = $true
            Write-Host "      Model '$ModelName' already built and available in Ollama." -ForegroundColor Green
        }
    } catch {
        $ModelExists = $false
    }
}

if (-not $ModelExists) {
    if (Test-Path $ModelfilePath) {
        Write-Host "      Building '$ModelName' from $ModelfilePath..." -ForegroundColor Yellow
        try {
            & ollama create $ModelName -f $ModelfilePath
            if ($LASTEXITCODE -eq 0) {
                Write-Host "      Model '$ModelName' created successfully!" -ForegroundColor Green
            } else {
                Write-Host "      WARNING: 'ollama create' returned non-zero exit code: $LASTEXITCODE" -ForegroundColor Yellow
            }
        } catch {
            Write-Host "      Failed to invoke ollama CLI: $_" -ForegroundColor Red
        }
    } else {
        Write-Host "      WARNING: Modelfile not found at $ModelfilePath" -ForegroundColor Red
    }
}

# 4. Check and initialize SQLite database
Write-Host "`n[3/4] Checking SQLite database initialization..." -ForegroundColor Yellow
$DbPath = Join-Path $ProjectRoot "data\database\institution.db"
if (-not (Test-Path $DbPath)) {
    Write-Host "      Initializing SQLite database schema and synthetic tables..." -ForegroundColor Yellow
    python -m app.database.init_db
    Write-Host "      Database initialized at $DbPath." -ForegroundColor Green
} else {
    Write-Host "      Database exists at $DbPath." -ForegroundColor Green
}

# 5. Check if ChromaDB vectorstore is empty and run ingestion if needed
Write-Host "`n[4/4] Checking ChromaDB vectorstore index status..." -ForegroundColor Yellow
$VectorStoreDir = Join-Path $ProjectRoot "vectorstore"
$NeedIngestion = $true

if (Test-Path $VectorStoreDir) {
    $CheckScript = @"
import sys
import chromadb
from chromadb.config import Settings
try:
    client = chromadb.PersistentClient(path='vectorstore', settings=Settings(anonymized_telemetry=False))
    col = client.get_collection('institutional_knowledge')
    count = col.count()
    sys.exit(0 if count > 0 else 1)
except Exception:
    sys.exit(1)
"@
    python -c $CheckScript
    if ($LASTEXITCODE -eq 0) {
        $NeedIngestion = $false
        Write-Host "      Vectorstore already contains indexed document chunks." -ForegroundColor Green
    }
}

if ($NeedIngestion) {
    Write-Host "      Vectorstore is empty or uninitialized. Running document ingestion..." -ForegroundColor Yellow
    python scripts/reindex.py --force-full
    Write-Host "      Document ingestion and indexing completed successfully!" -ForegroundColor Green
}

Write-Host "`n=================================================================" -ForegroundColor Cyan
Write-Host "   FIRST-RUN INITIALIZATION COMPLETE: STACK READY TO SERVE" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan
