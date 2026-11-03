"""Export Chain and Training Error Diagnostic Tool (STEP T6).

Reads error logs or terminal traces from stdin or file and analyzes failure stages:
- merge: LoRA adapter merge with base weights
- convert: HF weights conversion to GGUF format (convert_hf_to_gguf.py)
- quantize: GGUF quantization (llama-quantize to Q4_K_M)
- create: Ollama model creation (ollama create -f Modelfile)
- run: Ollama runtime inference and behavioral validation
"""

import re
import sys
from typing import Dict, Tuple

# Robust UTF-8 console output for Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def diagnose_trace(log_text: str) -> Dict[str, str]:
    """Diagnoses export chain error and returns structured diagnosis."""
    # 1. Merge Stage Failures
    if re.search(r"(merge_lora|merge_and_unload|peft.*merge|LoraModel.*merge)", log_text, re.IGNORECASE):
        if re.search(r"(out of memory|CUDA out of memory|RAM|OOM)", log_text, re.IGNORECASE):
            return {
                "stage": "merge",
                "diagnosis": "Out of memory during LoRA weight merge.",
                "remedy": "Use --device cuda if GPU has VRAM headroom, or merge in fp16 on CPU with swap.",
            }
        if re.search(r"(FileNotFoundError|adapter_model\.bin|adapter_model\.safetensors|adapter_config\.json)", log_text, re.IGNORECASE):
            return {
                "stage": "merge",
                "diagnosis": "Missing adapter checkpoint files in run output directory.",
                "remedy": "Verify training run completed and wrote adapter_model.safetensors and adapter_config.json.",
            }

    # 2. Convert Stage Failures (llama.cpp convert_hf_to_gguf.py)
    if re.search(r"(convert_hf_to_gguf|convert\.py|gguf-py|Model architecture.*not supported)", log_text, re.IGNORECASE):
        if re.search(r"(not supported|unsupported architecture|KeyError: 'qwen2')", log_text, re.IGNORECASE):
            return {
                "stage": "convert",
                "diagnosis": "llama.cpp convert script does not recognize model architecture.",
                "remedy": "Update llama.cpp checkout or ensure model config.json contains valid architectures field.",
            }
        if re.search(r"(ModuleNotFoundError: No module named 'gguf'|No module named 'sentencepiece')", log_text, re.IGNORECASE):
            return {
                "stage": "convert",
                "diagnosis": "Missing gguf conversion dependencies in Python environment.",
                "remedy": "Install requirements from llama.cpp/requirements.txt or use pre-converted base GGUF + adapter.",
            }

    # 3. Quantize Stage Failures (llama-quantize)
    if re.search(r"(llama-quantize|llama_model_quantize|failed to quantize|quantize.*failed)", log_text, re.IGNORECASE):
        return {
            "stage": "quantize",
            "diagnosis": "llama-quantize failure or invalid quant format.",
            "remedy": "Verify llama-quantize binary path, confirm f16 input exists, and target Q4_K_M.",
        }

    # 4. Ollama Create Stage Failures
    if re.search(r"(ollama create|Modelfile|failed to parse Modelfile|error creating model|unsupported model format)", log_text, re.IGNORECASE):
        if re.search(r"(TEMPLATE|invalid template|parse error)", log_text, re.IGNORECASE):
            return {
                "stage": "ollama create",
                "diagnosis": "Modelfile TEMPLATE syntax or prompt delimiter error.",
                "remedy": "Copy TEMPLATE and stop parameters verbatim from `ollama show <base> --modelfile`.",
            }
        if re.search(r"(GGUF.*version|invalid magic|not a valid gguf)", log_text, re.IGNORECASE):
            return {
                "stage": "ollama create",
                "diagnosis": "Ollama rejected GGUF file format or version.",
                "remedy": "Use ADAPTER syntax in Modelfile (FROM <base>, ADAPTER <path>) or update Ollama binary.",
            }
        return {
            "stage": "ollama create",
            "diagnosis": "Ollama create encountered an error during model packaging.",
            "remedy": "Verify Modelfile syntax, paths, and permissions.",
        }

    # 5. Ollama Run Stage Failures
    if re.search(r"(ollama run|connection refused|model not found|context size exceeded)", log_text, re.IGNORECASE):
        return {
            "stage": "ollama run",
            "diagnosis": "Ollama runtime error during model execution.",
            "remedy": "Check `ollama list`, ensure daemon is active on 127.0.0.1:11434, and verify model tag.",
        }

    # 6. Fallback / Generic
    return {
        "stage": "general_export",
        "diagnosis": "Unclassified export or runtime error.",
        "remedy": "Inspect full error trace and check intermediate files in training/merged and training/runs/.",
    }


def main():
    if len(sys.argv) > 1 and sys.argv[1] != "-":
        with open(sys.argv[1], "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    else:
        content = sys.stdin.read()

    res = diagnose_trace(content)

    print("=" * 65)
    print("             EXPORT CHAIN DIAGNOSTIC REPORT (STEP T6)")
    print("=" * 65)
    print(f" Identified Stage : {res['stage'].upper()}")
    print(f" Diagnosis        : {res['diagnosis']}")
    print(f" Recommended Fix  : {res['remedy']}")
    print("=" * 65)


if __name__ == "__main__":
    main()

