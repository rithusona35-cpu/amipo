"""Error Signatures Registry and Classification for Training Doctor (STEP T9).

Maintains a curated catalog of training and export error signatures with prioritized
regex matching against real terminal log output, confirmed root causes, and verified fixes.
"""

from dataclasses import asdict, dataclass
import re
from typing import Any, Dict, List, Optional


@dataclass
class ErrorSignature:
    id: str
    priority: int  # Lower number = higher priority (evaluated in ascending order)
    title: str
    patterns: List[str]  # Raw regex strings taken directly from real log lines
    cause: str
    ordered_fixes: List[str]
    auto: Optional[str] = None  # None/null unless automatic retry is provably safe


# Curated catalog of known error signatures
# Order is determined dynamically by priority (ascending)
ERROR_SIGNATURES: List[ErrorSignature] = [
    # -------------------------------------------------------------------------
    # Priority 10-19: Specific Checkpoint & Serialization Errors
    # -------------------------------------------------------------------------
    ErrorSignature(
        id="torch_weights_only_unpickling",
        priority=10,
        title="PyTorch 2.6 Weights-Only Unpickling Error on RNG State",
        patterns=[
            r"(_pickle\.UnpicklingError:\s*Weights\s*only\s*load\s*failed)",
            r"(Unsupported\s*global:\s*GLOBAL\s*numpy\.core\.multiarray\._reconstruct)",
            r"(Re-running\s*torch\.load\s*with\s*`weights_only=False`)",
        ],
        cause="PyTorch 2.6 defaulted torch.load(weights_only=True), blocking legacy NumPy RNG reconstruction in checkpoint rng_state.pth files.",
        ordered_fixes=[
            "Call torch.serialization.add_safe_globals([numpy.core.multiarray._reconstruct, numpy.ndarray, numpy.dtype]) before checkpoint resume.",
            "Pass weights_only=False when loading trusted local optimizer/scheduler checkpoint artifacts.",
        ],
        auto=None,
    ),

    ErrorSignature(
        id="corrupt_or_truncated_checkpoint_resume",
        priority=12,
        title="Corrupted or Incomplete Checkpoint on Resume",
        patterns=[
            r"(RuntimeError:\s*PytorchStreamReader\s*failed\s*reading\s*zip\s*archive:\s*failed\s*finding\s*central\s*directory)",
            r"(FileNotFoundError:.*(?:trainer_state\.json|optimizer\.pt|scheduler\.pt))",
            r"(RuntimeError:.*(?:_open_zipfile_reader|failed\s*reading\s*zip\s*archive))",
        ],
        cause="Attempting to resume training from an interrupted, truncated, or incomplete checkpoint directory lacking trainer_state.json or containing a partially written optimizer/weights zip archive.",
        ordered_fixes=[
            "Inspect checkpoint directory and verify file sizes: optimizer.pt (~20 MB), adapter_model.safetensors, and trainer_state.json.",
            "Remove or rename the incomplete checkpoint-* folder so training resumes from the preceding intact checkpoint or starts fresh.",
            "Ensure --resume is only passed when a verified, complete checkpoint directory exists with all state files intact.",
        ],
        auto=None,
    ),

    # -------------------------------------------------------------------------
    # Priority 20-29: Specific Evaluation Loop OOM Errors
    # -------------------------------------------------------------------------
    ErrorSignature(
        id="eval_logits_memory_oom",
        priority=20,
        title="CUDA OOM in Evaluation Logits Allocation",
        patterns=[
            r"(OutOfMemoryError:.*Tried to allocate.*(?:\bin\s+prediction_step|\bin\s+evaluation_loop|\bcompute_loss|\bcross_entropy))",
            r"(evaluation_loop.*(?:CUDA\s*out\s*of\s*memory|OutOfMemoryError))",
            r"(prediction_step.*(?:CUDA\s*out\s*of\s*memory|OutOfMemoryError))",
        ],
        cause="Validation evaluation batched sequence predictions without logit accumulation, allocating (eval_batch_size * seq_len * 152k vocab) logits simultaneously in VRAM.",
        ordered_fixes=[
            "Set per_device_eval_batch_size=1 in TrainingArguments.",
            "Set eval_accumulation_steps=1 to stream eval predictions to host CPU.",
            "Lower eval max_seq_len or truncate validation sequences.",
        ],
        auto=None,
    ),

    # -------------------------------------------------------------------------
    # Priority 30-39: General Forward/Backward Training OOM Errors
    # -------------------------------------------------------------------------
    ErrorSignature(
        id="cuda_training_memory_oom",
        priority=30,
        title="CUDA Out Of Memory in Forward/Backward Pass",
        patterns=[
            r"(torch\.cuda\.OutOfMemoryError:\s*CUDA\s*out\s*of\s*memory)",
            r"(CUDA\s*out\s*of\s*memory\.\s*Tried\s*to\s*allocate)",
            r"(OutOfMemoryError:\s*CUDA\s*out\s*of\s*memory)",
        ],
        cause="Peak activation or optimizer state memory during backpropagation exceeded available GPU VRAM ceiling.",
        ordered_fixes=[
            "Enable gradient checkpointing (gradient_checkpointing=True).",
            "Set per_device_train_batch_size=1 and compensate with higher gradient_accumulation_steps.",
            "Reduce --max-seq-len (e.g. from 1024 to 512).",
            "Set PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True to prevent VRAM fragmentation.",
        ],
        auto="retry_with_reduced_seq_len",
    ),

    # -------------------------------------------------------------------------
    # Priority 40-49: Loss Instability & Divergence
    # -------------------------------------------------------------------------
    ErrorSignature(
        id="loss_divergence_nan",
        priority=40,
        title="Loss Divergence or NaN Floating Point Overflow",
        patterns=[
            r"(loss\s*is\s*nan|loss:\s*nan|Loss\s*diverged\s*to\s*NaN)",
            r"(FloatingPointError:\s*Loss\s*diverged)",
            r"(Loss\s*did\s*not\s*decrease\s*over\s*optimization\s*steps)",
        ],
        cause="Learning rate too high, improper mixed precision scaling, or unmasked label tokens causing gradient overflow.",
        ordered_fixes=[
            "Lower learning rate by 2x-5x (e.g. from 2e-4 to 5e-5).",
            "Verify bf16/fp16 settings match GPU hardware capability.",
            "Increase warmup ratio (e.g. warmup_ratio=0.10) and enable max_grad_norm=1.0.",
        ],
        auto=None,
    ),

    # -------------------------------------------------------------------------
    # Priority 50-59: Hardware, Power, and Driver Failures
    # -------------------------------------------------------------------------
    ErrorSignature(
        id="gpu_hardware_or_driver_crash",
        priority=50,
        title="GPU Device Disconnection, Driver Crash, or Device-Side Assert",
        patterns=[
            r"(CUDA\s*error:\s*device-side\s*assert\s*triggered)",
            r"(cudaGetDeviceCount.*(?:error|failed))",
            r"(CUDA\s*kernel\s*error|device\s*disconnected|illegal\s*memory\s*access)",
            r"(GPU.*(?:fallen off the bus|driver failure))",
        ],
        cause="Hardware link disruption (eGPU/Thunderbolt), power throttling, overheating, or corrupted NVIDIA kernel state.",
        ordered_fixes=[
            "Check physical cable connection and ensure laptop is on mains power with High Performance plan.",
            "Inspect nvidia-smi temperature and performance states.",
            "Reboot system to re-initialize NVIDIA kernel driver.",
        ],
        auto=None,
    ),

    # -------------------------------------------------------------------------
    # Priority 60-69: Python & Training Environment Faults
    # -------------------------------------------------------------------------
    ErrorSignature(
        id="environment_dependency_missing",
        priority=60,
        title="Missing Dependencies or CUDA Compilation Mismatch",
        patterns=[
            r"(ModuleNotFoundError:\s*No\s*module\s*named)",
            r"(ImportError:\s*cannot\s*import\s*name)",
            r"(torch\s*not\s*compiled\s*with\s*cuda)",
            r"(CUDA\s*version\s*mismatch)",
        ],
        cause="Incomplete .venv-train virtual environment, missing pip package, or PyTorch CPU-only build installed.",
        ordered_fixes=[
            "Run python scripts/check_train_env.py to identify missing packages.",
            "Rebuild .venv-train from training/requirements-train.lock.txt.",
        ],
        auto=None,
    ),

    # -------------------------------------------------------------------------
    # Priority 70-79: File I/O, Serialization, Disk Full
    # -------------------------------------------------------------------------
    ErrorSignature(
        id="export_io_or_disk_full",
        priority=70,
        title="Adapter Serialization, Permission, or Disk Full Error",
        patterns=[
            r"(PermissionError:\s*\[Errno\s*13\])",
            r"(OSError:\s*\[Errno\s*28\]\s*No\s*space\s*left\s*on\s*device)",
            r"(save_pretrained\s*failed)",
        ],
        cause="Insufficient disk space on target partition or file lock preventing model weights export.",
        ordered_fixes=[
            "Verify destination disk has at least 10 GB free space.",
            "Check write permissions on training/runs and training/merged directories.",
        ],
        auto=None,
    ),
]


def get_signatures_by_priority() -> List[ErrorSignature]:
    """Returns signatures sorted by priority (lowest number / highest priority first)."""
    return sorted(ERROR_SIGNATURES, key=lambda s: s.priority)


def classify_error_trace(log_text: str) -> Optional[Dict[str, Any]]:
    """Matches log_text against the error signature catalog and returns the top match."""
    sorted_sigs = get_signatures_by_priority()
    for sig in sorted_sigs:
        for pattern in sig.patterns:
            if re.search(pattern, log_text, re.IGNORECASE):
                res = asdict(sig)
                res["matched_pattern"] = pattern
                return res
    return None

