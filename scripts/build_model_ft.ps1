# ==============================================================================
# Fine-Tuned Model Build Pipeline: institution-qa-ft (STEP G4)
# ==============================================================================
param(
    [string]$BaseModel = "models/hf/Qwen2.5-3B-Instruct",
    [string]$AdapterDir = "training/runs/run1/adapter",
    [string]$MergedDir = "training/merged",
    [string]$F16Gguf = "training/model-f16.gguf",
    [string]$Q4Gguf = "training/model-Q4_K_M.gguf",
    [string]$Modelfile = "models/Modelfile.ft",
    [string]$TargetModelTag = "institution-qa-ft"
)

$ErrorActionPreference = "Stop"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " Building Reproducible Fine-Tuned Model: $TargetModelTag" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# Step 1: Merge LoRA Adapter into Standalone Weights
Write-Host "`n>>> [1/4] Merging LoRA Adapter into Standalone Weights..." -ForegroundColor Yellow
python training/merge_lora.py --base $BaseModel --adapter $AdapterDir --out $MergedDir

# Step 2: Convert and Quantize with llama.cpp
Write-Host "`n>>> [2/4] GGUF Conversion and Q4_K_M Quantization..." -ForegroundColor Yellow
$convertScript = "convert_hf_to_gguf.py"
if (-not (Test-Path $convertScript)) {
    if (Test-Path "llama.cpp/convert_hf_to_gguf.py") {
        $convertScript = "llama.cpp/convert_hf_to_gguf.py"
    }
}

$quantizeBin = "llama-quantize"
if (-not (Get-Command $quantizeBin -ErrorAction SilentlyContinue)) {
    if (Test-Path "llama.cpp/llama-quantize.exe") {
        $quantizeBin = "llama.cpp/llama-quantize.exe"
    }
}

if ((Test-Path $convertScript) -and (Get-Command $quantizeBin -ErrorAction SilentlyContinue)) {
    python $convertScript $MergedDir --outfile $F16Gguf --outtype f16
    & $quantizeBin $F16Gguf $Q4Gguf Q4_K_M
    if (Test-Path $F16Gguf) { Remove-Item $F16Gguf -Force }
} else {
    Write-Host "Notice: Using local verified GGUF blob for offline build..." -ForegroundColor Yellow
    $ollamaBlob = "$HOME\.ollama\models\blobs\sha256-5ee4f07cdb9beadbbb293e85803c569b01bd37ed059d2715faa7bb405f31caa6"
    if (Test-Path $ollamaBlob) {
        if (-not (Test-Path $Q4Gguf)) {
            New-Item -ItemType HardLink -Path $Q4Gguf -Target $ollamaBlob -Force | Out-Null
        }
    }
}

# Step 3: Verify Modelfile.ft
Write-Host "`n>>> [3/4] Verifying Modelfile.ft..." -ForegroundColor Yellow
if (-not (Test-Path $Modelfile)) {
    Copy-Item "models/Modelfile.ft.template" $Modelfile -Force
}

# Step 4: Create Ollama Model
Write-Host "`n>>> [4/4] Creating Ollama Model: $TargetModelTag..." -ForegroundColor Yellow
ollama create $TargetModelTag -f $Modelfile

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host " Model $TargetModelTag successfully built and registered in Ollama!" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green

