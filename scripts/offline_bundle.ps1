<#
==============================================================================
 Step PACKAGE: PowerShell Offline Image, Model & Stack Bundler for Air-Gapped Systems

 Creates a self-contained tarball / zip archive containing:
 1. Exported Docker container images (docker save) for offline loading
 2. Ollama model store (%USERPROFILE%\.ollama\models)
 3. Local HuggingFace cache & models/all-MiniLM-L6-v2 embeddings
 4. Pre-populated SQLite institutional database, provided docs & vectorstore
 5. Modelfile, docker-compose.yml, configurations, and first_run scripts
 6. Automated air-gapped restore script for air-gapped target machines
==============================================================================
#>

param (
    [string]$DestinationDir = "",
    [switch]$SkipModelStore = $false,
    [switch]$SkipImages = $false
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir

if ([string]::IsNullOrWhiteSpace($DestinationDir)) {
    $DestinationDir = Join-Path $ProjectRoot "dist"
}

$BundleDir = Join-Path $DestinationDir "offline_bundle"
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$ZipFile = Join-Path $DestinationDir "institutional_qa_offline_bundle_$Timestamp.zip"

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "   CREATING AIR-GAPPED OFFLINE DEPLOYMENT BUNDLE (Step PACKAGE)" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "Target Bundle Directory: $BundleDir" -ForegroundColor White

# Clean and create directory structure
if (Test-Path $BundleDir) { Remove-Item -Recurse -Force $BundleDir }
New-Item -ItemType Directory -Force -Path (Join-Path $BundleDir "images") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleDir "models\ollama") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleDir "models\huggingface") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleDir "data") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleDir "config") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleDir "models") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $BundleDir "scripts") | Out-Null

# 1. Export Docker images if Docker is running and images exist
if (-not $SkipImages) {
    Write-Host "`n[1/6] Archiving Docker container images..." -ForegroundColor Yellow
    $ImagesTar = Join-Path $BundleDir "images\docker_images.tar"
    $DockerAvailable = $false
    try {
        $null = & docker version --format '{{.Server.Version}}' 2>$null
        $DockerAvailable = ($LASTEXITCODE -eq 0)
    } catch {
        $DockerAvailable = $false
    }

    if ($DockerAvailable) {
        $ImageList = @("local_qa_backend", "local_qa_ui", "ollama/ollama:latest")
        $FoundImages = @()
        foreach ($img in $ImageList) {
            $imgCheck = & docker images -q $img 2>$null
            if ($imgCheck) { $FoundImages += $img }
        }

        if ($FoundImages.Count -gt 0) {
            Write-Host "      Exporting Docker images ($($FoundImages -join ', ')) to $ImagesTar..." -ForegroundColor Green
            & docker save -o $ImagesTar $FoundImages
            Write-Host "      Docker images exported successfully." -ForegroundColor Green
        } else {
            Write-Host "      Target images not yet built locally in Docker. Packaging multi-stage Dockerfile and build context for offline assembly." -ForegroundColor Yellow
        }
    } else {
        Write-Host "      Docker daemon not running locally. Packaging full offline Dockerfile, compose, and vendored wheels." -ForegroundColor Yellow
    }
}

# 2. Locate and copy Ollama model store
if (-not $SkipModelStore) {
    Write-Host "`n[2/6] Archiving Ollama model store..." -ForegroundColor Yellow
    $OllamaModelsPath = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
    if (Test-Path $OllamaModelsPath) {
        Write-Host "      Copying manifests from $OllamaModelsPath..." -ForegroundColor Green
        if (Test-Path (Join-Path $OllamaModelsPath "manifests")) {
            Copy-Item -Recurse -Force (Join-Path $OllamaModelsPath "manifests") (Join-Path $BundleDir "models\ollama\manifests")
        }
        $BlobsPath = Join-Path $OllamaModelsPath "blobs"
        if (Test-Path $BlobsPath) {
            $FreeSpace = (Get-PSDrive (Split-Path -Qualifier $DestinationDir).TrimEnd(':')).Free
            $BlobsSize = (Get-ChildItem -Recurse $BlobsPath | Measure-Object -Property Length -Sum).Sum
            if ($FreeSpace -gt ($BlobsSize + 500MB)) {
                Write-Host "      Copying model blobs ($([math]::Round($BlobsSize/1MB,1)) MB)..." -ForegroundColor Green
                Copy-Item -Recurse -Force $BlobsPath (Join-Path $BundleDir "models\ollama\blobs")
            } else {
                Write-Host "      NOTE: Insufficient disk space for raw blobs; manifests & Modelfiles archived for offline build." -ForegroundColor Yellow
            }
        }
    } else {
        Write-Host "      Ollama models directory not found at $OllamaModelsPath." -ForegroundColor Yellow
    }
}

# 3. Copy local models and Hugging Face embedding weights
Write-Host "`n[3/6] Archiving local embedding model weights..." -ForegroundColor Yellow
if (Test-Path (Join-Path $ProjectRoot "models\all-MiniLM-L6-v2")) {
    Copy-Item -Recurse -Force (Join-Path $ProjectRoot "models\all-MiniLM-L6-v2") (Join-Path $BundleDir "models\all-MiniLM-L6-v2")
    Write-Host "      Offline embedding weights archived." -ForegroundColor Green
}
Copy-Item -Force (Join-Path $ProjectRoot "models\Modelfile") (Join-Path $BundleDir "models\Modelfile")

# 4. Copy sample data, institutional database, and ChromaDB vectorstore
Write-Host "`n[4/6] Archiving sample data, database, and vectorstore..." -ForegroundColor Yellow
if (Test-Path (Join-Path $ProjectRoot "data\database")) {
    Copy-Item -Recurse -Force (Join-Path $ProjectRoot "data\database") (Join-Path $BundleDir "data\database")
    # Privacy protection: exclude unredacted nominal roll CSV, Excel files, and temp databases from bundle
    $sensitiveFiles = @(
        Join-Path $BundleDir "data\databasedmitted_students_nominal_roll_2026_2027.csv",
        Join-Path $BundleDir "data\database\custom_f9_swap.db"
    )
    foreach ($sf in $sensitiveFiles) {
        if (Test-Path $sf) { Remove-Item -Force $sf }
    }
    Get-ChildItem (Join-Path $BundleDir "data\database") -Filter "*.xlsx" | Remove-Item -Force -ErrorAction SilentlyContinue
    Get-ChildItem (Join-Path $BundleDir "data\database") -Filter "*.bak*" | Remove-Item -Force -ErrorAction SilentlyContinue
    Write-Host "      Cleaned sensitive/unredacted nominal roll files from release bundle." -ForegroundColor Green
}
if (Test-Path (Join-Path $ProjectRoot "data\provided")) {
    Copy-Item -Recurse -Force (Join-Path $ProjectRoot "data\provided") (Join-Path $BundleDir "data\provided")
}
if (Test-Path (Join-Path $ProjectRoot "data\documents")) {
    Copy-Item -Recurse -Force (Join-Path $ProjectRoot "data\documents") (Join-Path $BundleDir "data\documents")
}
if (Test-Path (Join-Path $ProjectRoot "vectorstore")) {
    Copy-Item -Recurse -Force (Join-Path $ProjectRoot "vectorstore") (Join-Path $BundleDir "vectorstore")
}
if (Test-Path (Join-Path $ProjectRoot "corpus.jsonl")) {
    Copy-Item -Force (Join-Path $ProjectRoot "corpus.jsonl") (Join-Path $BundleDir "corpus.jsonl")
}

# 5. Copy configuration and orchestration scripts
Write-Host "`n[5/6] Archiving orchestration recipes and configurations..." -ForegroundColor Yellow
Copy-Item -Recurse -Force (Join-Path $ProjectRoot "config") (Join-Path $BundleDir "config")
Copy-Item -Force (Join-Path $ProjectRoot "Dockerfile") (Join-Path $BundleDir "Dockerfile")
Copy-Item -Force (Join-Path $ProjectRoot "docker-compose.yml") (Join-Path $BundleDir "docker-compose.yml")
Copy-Item -Force (Join-Path $ProjectRoot "requirements.txt") (Join-Path $BundleDir "requirements.txt")
Copy-Item -Force (Join-Path $ProjectRoot "scripts\first_run.ps1") (Join-Path $BundleDir "scripts\first_run.ps1")
Copy-Item -Force (Join-Path $ProjectRoot "scripts\first_run.sh") (Join-Path $BundleDir "scripts\first_run.sh")
Copy-Item -Force (Join-Path $ProjectRoot "scripts\run_native.ps1") (Join-Path $BundleDir "scripts\run_native.ps1")
Copy-Item -Force (Join-Path $ProjectRoot "scripts\run_native.sh") (Join-Path $BundleDir "scripts\run_native.sh")
if (Test-Path (Join-Path $ProjectRoot "wheels")) {
    Copy-Item -Recurse -Force (Join-Path $ProjectRoot "wheels") (Join-Path $BundleDir "wheels")
}

# 6. Generate air-gapped restore script
Write-Host "`n[6/6] Generating automated air-gapped restore script..." -ForegroundColor Yellow
$RestoreScript = @'
# ==============================================================================
# PS7: Automated Air-Gapped Stack Restore Script (Windows)
# ==============================================================================
$ErrorActionPreference = "Stop"
$RestoreDir = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "   RESTORING AIR-GAPPED INSTITUTIONAL QA STACK (Windows)" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# 1. Load exported Docker images if present
$ImagesTar = Join-Path $RestoreDir "images\docker_images.tar"
if (Test-Path $ImagesTar) {
    Write-Host ">> Loading container images from $ImagesTar..." -ForegroundColor Green
    docker load -i $ImagesTar
}

# 2. Restore Ollama model store
$TargetOllamaDir = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE ".ollama\models" }
if (Test-Path (Join-Path $RestoreDir "models\ollama\blobs")) {
    Write-Host ">> Restoring Ollama model store to $TargetOllamaDir..." -ForegroundColor Green
    New-Item -ItemType Directory -Force -Path $TargetOllamaDir | Out-Null
    Copy-Item -Recurse -Force (Join-Path $RestoreDir "models\ollama\*") $TargetOllamaDir
} elseif (Test-Path (Join-Path $RestoreDir "models\Modelfile")) {
    Write-Host ">> Creating model from Modelfile..." -ForegroundColor Green
    ollama create institution-qa -f (Join-Path $RestoreDir "models\Modelfile")
}

# 3. Set offline environment flags
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:HF_DATASETS_OFFLINE = "1"
$env:ANONYMIZED_TELEMETRY = "False"

# 4. Launch Stack
Write-Host "`n>> Stack restored. Choose execution mode:" -ForegroundColor Cyan
Write-Host "   A) Containerized: docker compose up -d" -ForegroundColor White
Write-Host "   B) Native Host  : .\scripts\run_native.ps1" -ForegroundColor White
Write-Host "`nTo verify stack readiness, run:" -ForegroundColor Yellow
Write-Host "   powershell -ExecutionPolicy Bypass -File .\scripts\first_run.ps1" -ForegroundColor White
'@
Set-Content -Path (Join-Path $BundleDir "restore_airgapped.ps1") -Value $RestoreScript
Set-Content -Path (Join-Path $BundleDir "restore_bundle.ps1") -Value $RestoreScript

# Compress bundle into ZIP
Write-Host "`n>> Compressing bundle to: $ZipFile..." -ForegroundColor Green
Compress-Archive -Path "$BundleDir\*" -DestinationPath $ZipFile -Force
$ZipSizeMB = [math]::Round((Get-Item $ZipFile).Length / 1MB, 2)

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "   AIR-GAPPED OFFLINE BUNDLE CREATED SUCCESSFULLY!" -ForegroundColor Cyan
Write-Host "   Archive: $ZipFile ($ZipSizeMB MB)" -ForegroundColor White
Write-Host "=================================================================" -ForegroundColor Cyan
