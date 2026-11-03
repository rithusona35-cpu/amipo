"""Training Doctor and Supervisor Harness for QLoRA Fine-Tuning (STEP T0).

Monitors training runs, captures resource telemetry, logs step timing, detects failure
modes (T1-T6), and maintains attempts.json with complete diagnostics.

Diagnostics Taxonomy:
  - T1: Unknown / Unclassified Failure
  - T2: Memory / Out Of Memory (OOM)
  - T3: Loss Instability (NaN, Inf, Divergence)
  - T4: GPU or Power (Kernel crash, driver drop, device disconnect)
  - T5: Environment / Dependencies (Missing modules, CUDA mismatch)
  - T6: Export / Serialization (Saving weights, disk space, format errors)
"""

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

# Configure robust UTF-8 console output for Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("training_doctor")


def find_venv_python() -> str:
    """Finds the Python interpreter for .venv-train if available, else current."""
    venv_candidates = [
        Path(".venv-train/Scripts/python.exe"),
        Path(".venv-train/bin/python"),
    ]
    for c in venv_candidates:
        if c.exists():
            return str(c.resolve())
    return sys.executable


def parse_diagnostics(log_text: str, return_code: int) -> Dict[str, str]:
    """Classifies failures into T1-T6 categories based on terminal logs."""
    # First check curated error signatures registry (STEP T9)
    try:
        from training.error_signatures import classify_error_trace
        sig = classify_error_trace(log_text)
        if sig:
            type_map = {
                "corrupt_or_truncated_checkpoint_resume": ("T6", "checkpoint_corruption"),
                "torch_weights_only_unpickling": ("T6", "checkpoint_unpickling"),
                "eval_logits_memory_oom": ("T2", "eval_memory"),
                "cuda_training_memory_oom": ("T2", "memory"),
                "loss_divergence_nan": ("T3", "loss"),
                "gpu_hardware_or_driver_crash": ("T4", "gpu_power"),
                "environment_dependency_missing": ("T5", "environment"),
                "export_io_or_disk_full": ("T6", "export"),
            }
            ttype, tcat = type_map.get(sig["id"], ("T1", "error_signature"))
            return {
                "type": ttype,
                "category": tcat,
                "message": f"{sig['title']}: {sig['cause']}",
                "prompt_recommendation": f"{ttype} {tcat}: " + "; ".join(sig["ordered_fixes"]),
            }
    except Exception:
        pass

    # T2-Eval: Evaluation Logits OOM (STEP T1 learning)
    if re.search(r"(evaluation_loop|prediction_step|_evaluate|evaluate.*cross_entropy|Tried to allocate.*cross_entropy)", log_text, re.IGNORECASE) and re.search(r"(out of memory|OutOfMemoryError)", log_text, re.IGNORECASE):
        return {
            "type": "T2",
            "category": "eval_memory",
            "message": "CUDA Out Of Memory during validation evaluation (logits tensor allocation exceeded VRAM).",
            "prompt_recommendation": "T2 eval_memory: Set per_device_eval_batch_size=1 and eval_accumulation_steps=1 in TrainingArguments.",
        }

    # T2: Memory - General Training Forward/Backward OOM
    if re.search(r"(out of memory|CUDA out of memory|OutOfMemoryError|torch\.cuda\.OutOfMemoryError|Tried to allocate)", log_text, re.IGNORECASE):
        return {
            "type": "T2",
            "category": "memory",
            "message": "CUDA Out Of Memory encountered during forward/backward pass.",
            "prompt_recommendation": "T2 memory: Reduce --max-seq-len, raise --grad-accum, or verify batch_size is 1.",
        }

    # T3: Loss Instability
    if re.search(r"(loss is nan|loss.*nan|exploding loss|diverged|loss did not decrease|loss: nan)", log_text, re.IGNORECASE):
        return {
            "type": "T3",
            "category": "loss",
            "message": "Loss diverged to NaN or failed to decrease over optimization steps.",
            "prompt_recommendation": "T3 loss: Lower learning rate, increase warmup steps, or check gradient clipping.",
        }

    # T4: GPU or Power
    if re.search(r"(device-side assert|CUDA kernel error|driver failure|device disconnected|illegal memory access|GPU.*throttl)", log_text, re.IGNORECASE):
        return {
            "type": "T4",
            "category": "gpu_power",
            "message": "Hardware GPU / power / kernel crash or driver disconnection detected.",
            "prompt_recommendation": "T4 GPU or power: Check eGPU/cable connection, power supply, and NVIDIA driver logs.",
        }

    # T5: Environment
    if re.search(r"(ModuleNotFoundError|ImportError|CUDA version mismatch|torch not compiled with cuda)", log_text, re.IGNORECASE):
        return {
            "type": "T5",
            "category": "environment",
            "message": "Missing dependencies or CUDA version mismatch in execution environment.",
            "prompt_recommendation": "T5 environment: Reinstall PyTorch CUDA build or training/requirements-train.txt in .venv-train.",
        }

    # T6: Export / Serialization
    if re.search(r"(PermissionError|disk full|No space left on device|error saving|save_pretrained failed)", log_text, re.IGNORECASE):
        return {
            "type": "T6",
            "category": "export",
            "message": "Failed to serialize, export, or save adapter/weights to disk.",
            "prompt_recommendation": "T6 export: Check write permissions, disk space, and directory write access.",
        }

    # T1: Unknown
    return {
        "type": "T1",
        "category": "unknown",
        "message": f"Training process terminated with non-zero exit code {return_code}.",
        "prompt_recommendation": "T1 unknown: Inspect doctor_attempt.log for complete traceback.",
    }


def run_training_attempt(
    py_exec: str,
    training_args: List[str],
    out_dir: Path,
    attempt_num: int,
) -> Tuple[bool, int, float, str, Optional[Dict[str, Any]]]:
    """Runs a single training attempt, streaming stdout/stderr and logging."""
    cmd = [py_exec, "training/train_qlora.py"] + training_args
    log_file = out_dir / f"doctor_attempt_{attempt_num}.log"
    out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Doctor launching attempt #%d: %s", attempt_num, " ".join(cmd))
    t0 = time.time()
    captured_lines: List[str] = []

    with open(log_file, "w", encoding="utf-8") as lf:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            universal_newlines=True,
            encoding="utf-8",
            errors="replace",
        )

        for line in iter(proc.stdout.readline, ""):
            try:
                sys.stdout.write(line)
                sys.stdout.flush()
            except Exception:
                try:
                    sys.stdout.buffer.write(line.encode("utf-8", errors="replace"))
                    sys.stdout.buffer.flush()
                except Exception:
                    pass
            lf.write(line)
            captured_lines.append(line)

        proc.stdout.close()
        proc.wait()

    duration = round(time.time() - t0, 2)
    return_code = proc.returncode
    log_text = "".join(captured_lines)

    # Check for run_info.json
    run_info = None
    run_info_path = out_dir / "run_info.json"
    if run_info_path.exists():
        try:
            with open(run_info_path, "r", encoding="utf-8") as f:
                run_info = json.load(f)
        except Exception:
            pass

    success = (return_code == 0)
    return success, return_code, duration, log_text, run_info


def main() -> int:
    parser = argparse.ArgumentParser(description="Training Doctor Supervisor for QLoRA")
    parser.add_argument("--max-attempts", type=int, default=3, help="Maximum training retry attempts")
    args, unknown = parser.parse_known_args()

    # If '--' was passed in sys.argv, take everything after '--'
    training_args: List[str] = []
    if "--" in sys.argv:
        dash_idx = sys.argv.index("--")
        training_args = sys.argv[dash_idx + 1:]
    else:
        training_args = unknown

    # Determine output directory
    out_dir = Path("training/runs/run1")
    if "--out" in training_args:
        idx = training_args.index("--out")
        if idx + 1 < len(training_args):
            out_dir = Path(training_args[idx + 1])
    out_dir.mkdir(parents=True, exist_ok=True)

    py_exec = find_venv_python()
    logger.info("============================================================")
    logger.info(" TRAINING DOCTOR SUPERVISOR (STEP T0)")
    logger.info(" Python Interpreter : %s", py_exec)
    logger.info(" Max Attempts       : %d", args.max_attempts)
    logger.info(" Output Directory   : %s", out_dir)
    logger.info(" Sub-command args   : %s", " ".join(training_args))
    logger.info("============================================================")

    attempts_log: List[Dict[str, Any]] = []
    attempts_path = out_dir / "attempts.json"

    # Load existing attempts if resuming
    if attempts_path.exists():
        try:
            with open(attempts_path, "r", encoding="utf-8") as f:
                attempts_log = json.load(f)
        except Exception:
            attempts_log = []

    success = False
    final_run_info: Optional[Dict[str, Any]] = None

    for attempt_idx in range(1, args.max_attempts + 1):
        logger.info("\n>>> [DOCTOR] Starting Attempt %d of %d...", attempt_idx, args.max_attempts)
        start_ts = datetime.now(timezone.utc).isoformat()
        
        ok, ret_code, dur, logs, run_info = run_training_attempt(
            py_exec=py_exec,
            training_args=training_args,
            out_dir=out_dir,
            attempt_num=attempt_idx,
        )

        attempt_record: Dict[str, Any] = {
            "attempt": attempt_idx,
            "timestamp_utc": start_ts,
            "duration_seconds": dur,
            "exit_code": ret_code,
            "status": "SUCCESS" if ok else "FAILED",
            "diagnosis": None if ok else parse_diagnostics(logs, ret_code),
            "metrics": {
                "peak_vram_mb": run_info.get("peak_vram_mb") if run_info else None,
                "seconds_per_step": run_info.get("seconds_per_step") or run_info.get("avg_seconds_per_step") if run_info else None,
                "initial_loss": run_info.get("initial_loss") if run_info else None,
                "final_loss": run_info.get("final_loss") if run_info else None,
                "best_eval_loss": run_info.get("best_eval_loss") if run_info else None,
            } if run_info else None,
        }

        attempts_log.append(attempt_record)
        with open(attempts_path, "w", encoding="utf-8") as f:
            json.dump(attempts_log, f, indent=2)

        if ok:
            logger.info(">>> [DOCTOR] Attempt #%d SUCCEEDED in %.2fs!", attempt_idx, dur)
            success = True
            final_run_info = run_info
            break
        else:
            diag = attempt_record["diagnosis"]
            logger.error(
                ">>> [DOCTOR] Attempt #%d FAILED: %s [%s] -> %s",
                attempt_idx, diag["type"], diag["category"], diag["message"]
            )
            if attempt_idx < args.max_attempts:
                logger.info(">>> [DOCTOR] Preparing retry attempt %d...", attempt_idx + 1)
                time.sleep(2)

    logger.info("\n============================================================")
    logger.info(" TRAINING DOCTOR FINAL SUMMARY")
    logger.info(" Final Status  : %s", "SUCCESS" if success else "FAILED")
    logger.info(" Total Attempts: %d", len(attempts_log))
    logger.info(" Attempts File : %s", attempts_path)
    logger.info("============================================================")

    if not success:
        last_diag = attempts_log[-1]["diagnosis"] if attempts_log else None
        if last_diag:
            print("\n" + "!" * 70)
            print(f" DOCTOR DIAGNOSIS [{last_diag['type']} - {last_diag['category'].upper()}]")
            print(f" Message       : {last_diag['message']}")
            print(f" Recommendation: {last_diag['prompt_recommendation']}")
            print("!" * 70 + "\n")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
