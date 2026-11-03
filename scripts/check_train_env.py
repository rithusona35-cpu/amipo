"""Training Environment Verification Script (STEP G1).

Verifies that the separate training environment (.venv-train) is configured
with CUDA-enabled PyTorch, GPU driver support, and the full training stack
(transformers, peft, trl, bitsandbytes, accelerate, datasets).
"""

import sys
import os
from pathlib import Path

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def check_env() -> int:
    # Auto-dispatch to .venv-train if run from outer runtime environment
    venv_python = Path(__file__).resolve().parent.parent / ".venv-train" / "Scripts" / "python.exe"
    if not venv_python.exists():
        venv_python = Path(__file__).resolve().parent.parent / ".venv-train" / "bin" / "python"
    if venv_python.exists() and Path(sys.executable).resolve() != venv_python.resolve():
        import subprocess
        result = subprocess.run([str(venv_python), str(Path(__file__).resolve())] + sys.argv[1:])
        return result.returncode

    print("=" * 70)
    print("       TRAINING ENVIRONMENT VERIFICATION (STEP G1)")
    print("=" * 70)

    all_passed = True
    checks = []

    # 1. Python version check
    py_ver = sys.version.split()[0]
    py_ok = sys.version_info >= (3, 10)
    checks.append(("Python >= 3.10", py_ok, f"Python {py_ver} ({sys.executable})"))
    if not py_ok:
        all_passed = False

    # 2. PyTorch & CUDA availability
    torch_ok = False
    cuda_ok = False
    gpu_name = "N/A"
    vram_gb = 0.0
    cuda_ver = "N/A"
    try:
        import torch
        torch_ok = True
        torch_ver = torch.__version__
        cuda_ok = torch.cuda.is_available()
        cuda_ver = torch.version.cuda or "N/A"
        if cuda_ok:
            gpu_name = torch.cuda.get_device_name(0)
            props = torch.cuda.get_device_properties(0)
            vram_gb = round(props.total_memory / (1024**3), 2)
            checks.append(("PyTorch Installed", True, f"PyTorch {torch_ver} (CUDA {cuda_ver})"))
            checks.append(("CUDA Acceleration", True, f"Device 0: {gpu_name} ({vram_gb} GB VRAM)"))
        else:
            checks.append(("PyTorch Installed", True, f"PyTorch {torch_ver} (CPU only - CUDA not available)"))
            checks.append(("CUDA Acceleration", False, "torch.cuda.is_available() returned False"))
            all_passed = False
    except ImportError as e:
        checks.append(("PyTorch Installed", False, f"ImportError: {e}"))
        checks.append(("CUDA Acceleration", False, "PyTorch not installed"))
        all_passed = False

    # 3. CUDA Tensor Computation Test
    if cuda_ok:
        try:
            x = torch.randn(512, 512, device="cuda")
            y = torch.matmul(x, x)
            torch.cuda.synchronize()
            checks.append(("CUDA Tensor Computation", True, f"512x512 matrix mul verified on cuda:0"))
        except Exception as e:
            checks.append(("CUDA Tensor Computation", False, f"Execution failed: {e}"))
            all_passed = False
    else:
        checks.append(("CUDA Tensor Computation", False, "Skipped (no CUDA)"))

    # 4. Transformers
    try:
        import transformers
        checks.append(("Hugging Face Transformers", True, f"transformers {transformers.__version__}"))
    except ImportError as e:
        checks.append(("Hugging Face Transformers", False, f"ImportError: {e}"))
        all_passed = False

    # 5. PEFT (Parameter-Efficient Fine-Tuning)
    try:
        import peft
        checks.append(("PEFT (LoRA/QLoRA)", True, f"peft {peft.__version__}"))
    except ImportError as e:
        checks.append(("PEFT (LoRA/QLoRA)", False, f"ImportError: {e}"))
        all_passed = False

    # 6. TRL (Transformer Reinforcement Learning / SFTTrainer)
    try:
        import trl
        checks.append(("TRL (SFTTrainer)", True, f"trl {trl.__version__}"))
    except ImportError as e:
        checks.append(("TRL (SFTTrainer)", False, f"ImportError: {e}"))
        all_passed = False

    # 7. BitsAndBytes (4-bit/8-bit Quantization)
    try:
        import bitsandbytes as bnb
        checks.append(("BitsAndBytes Quantization", True, f"bitsandbytes {bnb.__version__}"))
    except ImportError as e:
        checks.append(("BitsAndBytes Quantization", False, f"ImportError: {e}"))
        all_passed = False

    # 8. Accelerate & Datasets
    try:
        import accelerate
        import datasets
        checks.append(("Accelerate & Datasets", True, f"accelerate {accelerate.__version__}, datasets {datasets.__version__}"))
    except ImportError as e:
        checks.append(("Accelerate & Datasets", False, f"ImportError: {e}"))
        all_passed = False

    # Print results table
    print()
    for name, ok, details in checks:
        tag = "[PASS]" if ok else "[FAIL]"
        print(f"  {tag} {name:<30} : {details}")

    print("-" * 70)
    # Sequence length suggestion based on VRAM
    if vram_gb >= 12.0:
        suggested_seq_len = 2048
    elif vram_gb >= 6.0:
        suggested_seq_len = 1024
    else:
        suggested_seq_len = 512

    print(f"  [SUGGESTION] GPU VRAM: {vram_gb} GB -> Suggested --max-seq-len: {suggested_seq_len}")
    print("-" * 70)

    if all_passed:
        print("  FINAL RESULT: ALL TRAINING CHECKS PASSED [Environment Ready]")
        print("=" * 70)
        return 0
    else:
        print("  FINAL RESULT: SOME CHECKS FAILED [Environment Needs Attention]")
        print("=" * 70)
        return 1


if __name__ == "__main__":
    sys.exit(check_env())
