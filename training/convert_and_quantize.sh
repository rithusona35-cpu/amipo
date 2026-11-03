#!/usr/bin/env bash
# ==============================================================================
# llama.cpp GGUF Conversion and Q4_K_M Quantization Pipeline
# ==============================================================================
set -euo pipefail

INPUT_HF_DIR="${1:-models/institution-qa-merged-hf}"
OUTPUT_F16_GGUF="models/institution-qa-f16.gguf"
OUTPUT_Q4_GGUF="models/institution-qa-q4_k_m.gguf"

echo "============================================================"
echo " Converting HuggingFace Model to GGUF and Quantizing to Q4_K_M"
echo " Input HF Dir: $INPUT_HF_DIR"
echo " Target GGUF : $OUTPUT_Q4_GGUF"
echo "============================================================"

# Check for convert_hf_to_gguf.py
if ! command -v convert_hf_to_gguf.py &> /dev/null && [ ! -f "convert_hf_to_gguf.py" ]; then
    echo "Notice: convert_hf_to_gguf.py not found in PATH."
    echo "Cloning lightweight llama.cpp conversion script if needed..."
    if [ ! -d "llama.cpp" ]; then
        git clone --depth 1 https://github.com/ggerganov/llama.cpp.git
    fi
    CONVERT_SCRIPT="llama.cpp/convert_hf_to_gguf.py"
else
    CONVERT_SCRIPT="convert_hf_to_gguf.py"
fi

echo ">>> Step 1: Converting HF weights to fp16 GGUF..."
python "$CONVERT_SCRIPT" "$INPUT_HF_DIR" --outtype f16 --outfile "$OUTPUT_F16_GGUF"

echo ">>> Step 2: Quantizing fp16 GGUF to Q4_K_M..."
if command -v llama-quantize &> /dev/null; then
    QUANTIZE_BIN="llama-quantize"
elif [ -f "llama.cpp/build/bin/llama-quantize" ]; then
    QUANTIZE_BIN="llama.cpp/build/bin/llama-quantize"
elif [ -f "llama.cpp/llama-quantize" ]; then
    QUANTIZE_BIN="llama.cpp/llama-quantize"
else
    echo "Error: llama-quantize executable not found. Please compile llama.cpp."
    exit 1
fi

"$QUANTIZE_BIN" "$OUTPUT_F16_GGUF" "$OUTPUT_Q4_GGUF" Q4_K_M

echo ">>> Step 3: Cleaning up intermediate fp16 GGUF..."
rm -f "$OUTPUT_F16_GGUF"

echo "============================================================"
echo " Conversion and Quantization Complete!"
echo " Quantized Model: $OUTPUT_Q4_GGUF"
ls -lh "$OUTPUT_Q4_GGUF"
echo "============================================================"
