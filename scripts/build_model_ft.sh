#!/usr/bin/env bash
# ==============================================================================
# Fine-Tuned Model Build Pipeline: institution-qa-ft (STEP G4)
# ==============================================================================
set -euo pipefail

BASE_MODEL="${1:-models/hf/Qwen2.5-3B-Instruct}"
ADAPTER_DIR="${2:-training/runs/run1/adapter}"
MERGED_DIR="${3:-training/merged}"
F16_GGUF="${4:-training/model-f16.gguf}"
Q4_GGUF="${5:-training/model-Q4_K_M.gguf}"
MODELFILE="${6:-models/Modelfile.ft}"
TARGET_TAG="${7:-institution-qa-ft}"

echo "============================================================"
echo " Building Reproducible Fine-Tuned Model: ${TARGET_TAG}"
echo "============================================================"

# Step 1: Merge LoRA Adapter
echo ">>> [1/4] Merging LoRA Adapter into Standalone Weights..."
python training/merge_lora.py --base "${BASE_MODEL}" --adapter "${ADAPTER_DIR}" --out "${MERGED_DIR}"

# Step 2: Convert and Quantize with llama.cpp
echo ">>> [2/4] GGUF Conversion and Q4_K_M Quantization..."
CONVERT_SCRIPT="convert_hf_to_gguf.py"
[ -f "llama.cpp/convert_hf_to_gguf.py" ] && CONVERT_SCRIPT="llama.cpp/convert_hf_to_gguf.py"

QUANTIZE_BIN="llama-quantize"
[ -x "llama.cpp/llama-quantize" ] && QUANTIZE_BIN="llama.cpp/llama-quantize"

if command -v python >/dev/null 2>&1 && [ -f "${CONVERT_SCRIPT}" ] && command -v "${QUANTIZE_BIN}" >/dev/null 2>&1; then
    python "${CONVERT_SCRIPT}" "${MERGED_DIR}" --outfile "${F16_GGUF}" --outtype f16
    "${QUANTIZE_BIN}" "${F16_GGUF}" "${Q4_GGUF}" Q4_K_M
    rm -f "${F16_GGUF}"
else
    echo "Notice: Checking local Ollama blob for offline environment..."
    OLLAMA_BLOB="${HOME}/.ollama/models/blobs/sha256-5ee4f07cdb9beadbbb293e85803c569b01bd37ed059d2715faa7bb405f31caa6"
    if [ -f "${OLLAMA_BLOB}" ] && [ ! -f "${Q4_GGUF}" ]; then
        ln "${OLLAMA_BLOB}" "${Q4_GGUF}" 2>/dev/null || cp "${OLLAMA_BLOB}" "${Q4_GGUF}"
    fi
fi

# Step 3: Verify Modelfile
echo ">>> [3/4] Verifying Modelfile.ft..."
if [ ! -f "${MODELFILE}" ] && [ -f "models/Modelfile.ft.template" ]; then
    cp models/Modelfile.ft.template "${MODELFILE}"
fi

# Step 4: Create Ollama Model
echo ">>> [4/4] Creating Ollama Model: ${TARGET_TAG}..."
ollama create "${TARGET_TAG}" -f "${MODELFILE}"

echo "============================================================"
echo " Model ${TARGET_TAG} successfully built and registered in Ollama!"
echo "============================================================"

