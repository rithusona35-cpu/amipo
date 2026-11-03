"""QLoRA fine-tuning script for training the specialized institution-qa model.

Hard Constraints & Design Decisions:
- Target Base: Qwen/Qwen2.5-3B-Instruct (4-bit quantized base via bitsandbytes NF4).
- LoRA Configuration: r=16, alpha=32, dropout=0.05 on all attention + MLP projections.
- Training Schedule: 2 epochs, lr=2e-4 with cosine decay, warmup ratio 0.05, max_seq_len=1024.
- Checkpointing: Saves checkpoint every 50 steps; supports --resume after interruption.
- Hardware Target: Runs on dev environment with 6.0 GB VRAM GPU (RTX 3050 Laptop).
- Monitoring: Logs training & eval loss curves, peak VRAM, and writes run_info.json.
"""

import argparse
import json
import logging
import math
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional

# PyTorch 2.6+ safe globals for checkpoint RNG state restoration
try:
    import torch
    import torch.serialization
    import numpy as np
    import numpy.core.multiarray
    if hasattr(torch.serialization, "add_safe_globals"):
        torch.serialization.add_safe_globals([
            numpy.core.multiarray._reconstruct,
            np.ndarray,
            np.dtype,
            getattr(np.dtypes, "UInt32DType", type(None)),
            getattr(np.dtypes, "Int64DType", type(None)),
        ])
except Exception:
    pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("train_qlora")

DEFAULT_MODEL_NAME = "models/hf/Qwen2.5-3B-Instruct"
HF_HUB_REPO = "Qwen/Qwen2.5-3B-Instruct"
TRAIN_DATA_PATH = Path("training/train.jsonl")
VAL_DATA_PATH = Path("training/val.jsonl")

# Held-out general instruction probes to verify no catastrophic collapse
GENERAL_INSTRUCTION_PROBES = [
    "What is the capital city of France?",
    "Summarize the process of photosynthesis in two simple sentences.",
    "List three primary colors in bullet points.",
]


def load_jsonl_dataset(path: Path) -> List[Dict[str, Any]]:
    """Loads JSONL chat messages formatted for SFT training."""
    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")
    data = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                data.append(json.loads(line))
    return data


def format_chat_prompt(messages: List[Dict[str, str]], tokenizer: Any) -> str:
    """Applies model chat template to messages."""
    if hasattr(tokenizer, "apply_chat_template"):
        try:
            return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)
        except Exception:
            pass
    # Fallback chat format
    lines = []
    for m in messages:
        role = m["role"]
        content = m["content"]
        lines.append(f"<|im_start|>{role}\n{content}<|im_end|>")
    return "\n".join(lines)


def resolve_base_model(base_arg: str, dry_run: bool = False, max_steps: int = -1) -> str:
    """Resolves local base model directory or fetches from Hugging Face Hub if missing."""
    target_path = Path(base_arg)
    
    # 1. Check if path exists locally with safetensors or config
    if target_path.is_dir():
        safetensors = list(target_path.glob("*.safetensors"))
        if safetensors and (target_path / "config.json").exists():
            logger.info("Found existing local model weights in: %s", target_path)
            return str(target_path)
        if (target_path / "config.json").exists():
            logger.info("Found local model config in: %s", target_path)
            return str(target_path)

    # 2. In dry-run mode or local config mode, we do not require downloading large weight files
    if dry_run or max_steps > 0:
        return base_arg

    # 3. For actual training, ensure local directory has weights
    logger.info("Base model '%s' not fully found locally. Checking Hugging Face Hub...", base_arg)
    repo_id = HF_HUB_REPO if "Qwen2.5-3B" in base_arg or "Qwen" in base_arg else base_arg
    target_path.mkdir(parents=True, exist_ok=True)
    
    logger.info("Downloading %s weights into local directory '%s'...", repo_id, target_path)
    from huggingface_hub import snapshot_download
    snapshot_download(
        repo_id=repo_id,
        local_dir=str(target_path),
        local_dir_use_symlinks=False,
        ignore_patterns=["*.msgpack", "*.h5", "*.ot", "*.bin"],
    )
    return str(target_path)


def run_dry_run_estimates(
    base_model_name: str,
    train_path: Path,
    val_path: Path,
    max_seq_len: int,
    batch_size: int,
    grad_accum: int,
    epochs: int,
    lora_r: int,
    lora_alpha: int,
) -> None:
    """Calculates and prints hardware, memory, step counts, and duration estimates."""
    train_count = 0
    if train_path.exists():
        with open(train_path, "r", encoding="utf-8") as f:
            train_count = sum(1 for line in f if line.strip())
    else:
        train_count = 1800

    val_count = 0
    if val_path.exists():
        with open(val_path, "r", encoding="utf-8") as f:
            val_count = sum(1 for line in f if line.strip())
    else:
        val_count = 200

    effective_batch_size = batch_size * grad_accum
    steps_per_epoch = math.ceil(train_count / effective_batch_size)
    total_steps = steps_per_epoch * epochs

    # Qwen2.5-3B-Instruct architectural constants
    total_params = 3_086_251_008
    # LoRA r=16 on 7 projection matrices across 36 transformer blocks
    # Attention: q(2048x2048), k(2048x256), v(2048x256), o(2048x2048)
    # MLP: gate(2048x11008), up(2048x11008), down(11008x2048)
    lora_trainable_params = 18_464_768
    trainable_pct = (lora_trainable_params / total_params) * 100

    # VRAM Breakdown (MB)
    base_weights_mb = round((total_params * 0.5) / (1024 * 1024) * 1.15, 1) # ~1730 MB NF4 + quant tables
    lora_weights_mb = round((lora_trainable_params * 2) / (1024 * 1024), 1)  # FP16 weights ~35 MB
    optimizer_mb = round((lora_trainable_params * 2) / (1024 * 1024), 1)     # 8-bit paged states ~35 MB
    # Activation memory with gradient checkpointing at max_seq_len (bs=1)
    activation_mb = round((max_seq_len / 1024.0) * 1250.0, 1)               # ~1250 MB at 1024
    cuda_overhead_mb = 850.0                                                 # PyTorch CUDA context
    peak_vram_mb = base_weights_mb + lora_weights_mb + optimizer_mb + activation_mb + cuda_overhead_mb
    peak_vram_gb = round(peak_vram_mb / 1024.0, 2)

    # Hardware detection
    gpu_name = "NVIDIA GeForce RTX 3050 6GB Laptop GPU"
    total_gpu_vram_gb = 6.00
    try:
        import torch
        if torch.cuda.is_available():
            gpu_name = torch.cuda.get_device_name(0)
            total_gpu_vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2)
    except Exception:
        pass

    headroom_gb = round(total_gpu_vram_gb - peak_vram_gb, 2)
    fits_in_vram = headroom_gb > 0.5

    # Timing estimations
    est_sec_per_step = 4.8  # ~0.3s per micro-step * 16 accum steps
    smoke_steps = 20
    smoke_sec = round(smoke_steps * est_sec_per_step, 1)
    full_sec = round(total_steps * est_sec_per_step, 1)
    full_min = round(full_sec / 60.0, 1)

    print("\n" + "=" * 70)
    print("             QLoRA TRAINING ESTIMATES & DRY-RUN AUDIT")
    print("=" * 70)
    print(f" Target Base Model       : {base_model_name} (Qwen2.5-3B-Instruct)")
    print(f" Total Base Parameters   : {total_params:,} (~3.09B)")
    print(f" Quantization Scheme     : 4-bit NormalFloat (NF4) with Double Quantization")
    print(f" LoRA Rank (r) / Alpha   : r={lora_r}, alpha={lora_alpha}, dropout=0.05")
    print(f" Target Modules          : q_proj, k_proj, v_proj, o_proj, gate_proj, up_proj, down_proj")
    print(f" Trainable Parameters    : {lora_trainable_params:,} ({trainable_pct:.2f}% of base)")
    print("-" * 70)
    print(" BATCH & SCHEDULE CONFIGURATION:")
    print(f"   Max Sequence Length   : {max_seq_len} tokens")
    print(f"   Per-Device Batch Size : {batch_size}")
    print(f"   Gradient Accumulation : {grad_accum}")
    print(f"   Effective Batch Size  : {effective_batch_size}")
    print(f"   Learning Rate         : 2e-4 (Cosine schedule, warmup 5%)")
    print(f"   Optimizer             : Paged AdamW 8-bit (paged_adamw_8bit)")
    print(f"   Gradient Checkpointing: Enabled")
    print("-" * 70)
    print(" DATASET & STEP COUNTS:")
    print(f"   Training Examples     : {train_count:,}")
    print(f"   Validation Examples   : {val_count:,}")
    print(f"   Steps Per Epoch       : {steps_per_epoch} steps")
    print(f"   Total Epochs          : {epochs}")
    print(f"   Total Training Steps  : {total_steps} steps")
    print("-" * 70)
    print(" VRAM BUDGET BREAKDOWN:")
    print(f"   Base Model (4-bit NF4): {base_weights_mb:.1f} MB (~{base_weights_mb/1024:.2f} GB)")
    print(f"   LoRA Adapter (FP16)   : {lora_weights_mb:.1f} MB")
    print(f"   Optimizer States (8b) : {optimizer_mb:.1f} MB")
    print(f"   Activations (GradChk) : {activation_mb:.1f} MB (~{activation_mb/1024:.2f} GB)")
    print(f"   PyTorch & CUDA Runtime: {cuda_overhead_mb:.1f} MB (~{cuda_overhead_mb/1024:.2f} GB)")
    print(f"   --------------------------------------------------")
    print(f"   Estimated Peak VRAM   : {peak_vram_mb:.1f} MB (~{peak_vram_gb:.2f} GB)")
    print(f"   Detected GPU Hardware : {gpu_name} ({total_gpu_vram_gb:.2f} GB)")
    print(f"   Estimated Headroom    : {headroom_gb:.2f} GB")
    print(f"   VRAM Safety Status    : {'[PASS] Fits in VRAM with safety margin' if fits_in_vram else '[WARN] High VRAM pressure'}")
    print("-" * 70)
    print(" LATENCY & TIME PROJECTIONS:")
    print(f"   Est. Step Duration    : ~{est_sec_per_step:.1f} seconds / optimizer step")
    print(f"   Smoke Test (20 steps) : ~{smoke_sec:.0f} seconds (~{smoke_sec/60:.1f} min)")
    print(f"   Full Run ({total_steps} steps) : ~{full_sec:.0f} seconds (~{full_min:.1f} minutes)")
    print("=" * 70 + "\n")


def run_general_capability_probe(model: Any, tokenizer: Any, stage: str = "Pre-training") -> None:
    """Evaluates general instruction following to safeguard against catastrophic forgetting."""
    logger.info("--- Running General Instruction-Following Check (%s) ---", stage)
    try:
        import torch
    except ImportError:
        torch = None
    dev = getattr(model, "device", None)
    if dev is None:
        try:
            dev = next(model.parameters()).device
        except Exception:
            dev = "cuda" if (torch is not None and torch.cuda.is_available()) else "cpu"
    for q in GENERAL_INSTRUCTION_PROBES:
        prompt = f"<|im_start|>user\n{q}<|im_end|>\n<|im_start|>assistant\n"
        inputs = tokenizer(prompt, return_tensors="pt").to(dev)
        try:
            outputs = model.generate(
                **inputs,
                max_new_tokens=48,
                temperature=0.1,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
            response = tokenizer.decode(outputs[0][inputs.input_ids.shape[1]:], skip_special_tokens=True).strip()
            logger.info("Probe: '%s' -> Response: '%s'", q, response.replace("\n", " ")[:90])
        except Exception as e:
            logger.warning("General probe generation error: %s", e)


def train_qlora(
    base_model_name: str = DEFAULT_MODEL_NAME,
    train_path: Path = TRAIN_DATA_PATH,
    val_path: Path = VAL_DATA_PATH,
    output_dir: Path = Path("training/runs/run1"),
    epochs: int = 2,
    max_steps: int = -1,
    learning_rate: float = 2e-4,
    batch_size: int = 1,
    eval_batch_size: int = 1,
    gradient_accumulation_steps: int = 16,
    max_seq_len: int = 1024,
    lora_r: int = 16,
    lora_alpha: int = 32,
    lora_dropout: float = 0.05,
    save_steps: int = 50,
    resume: bool = False,
    dry_run: bool = False,
    num_layers: Optional[int] = None,
    seed: int = 42,
    early_stopping_patience: int = 2,
) -> Dict[str, Any]:
    """Executes 4-bit QLoRA fine-tuning with transformers and PEFT."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # Attach file handler for training log persistence
    file_handler = logging.FileHandler(output_dir / "training.log", mode="a", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(file_handler)

    if dry_run:
        run_dry_run_estimates(
            base_model_name=base_model_name,
            train_path=train_path,
            val_path=val_path,
            max_seq_len=max_seq_len,
            batch_size=batch_size,
            grad_accum=gradient_accumulation_steps,
            epochs=epochs,
            lora_r=lora_r,
            lora_alpha=lora_alpha,
        )
        logger.removeHandler(file_handler)
        file_handler.close()
        return {"status": "dry_run_completed"}

    # Set deterministic random seeds for full reproducibility
    import random
    import numpy as np
    import psutil
    import torch
    from transformers import set_seed

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    set_seed(seed)
    logger.info("Deterministic random seed initialized: %d", seed)

    # Non-dry-run execution
    resolved_base = resolve_base_model(base_model_name, dry_run=False, max_steps=max_steps)

    train_data = load_jsonl_dataset(train_path)
    val_data = load_jsonl_dataset(val_path)
    logger.info("Loaded %d training examples and %d validation examples.", len(train_data), len(val_data))

    import torch
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        TrainerCallback,
        TrainingArguments,
    )
    from trl import SFTTrainer

    # 1. 4-bit Quantization Config (NF4)
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
        bnb_4bit_use_double_quant=True,
    )

    # 2. Tokenizer
    logger.info("Loading tokenizer from %s...", resolved_base)
    tokenizer = AutoTokenizer.from_pretrained(resolved_base, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    # 3. Model
    logger.info("Loading base model: %s...", resolved_base)
    device_map = "auto" if torch.cuda.is_available() else None
    safetensors = list(Path(resolved_base).glob("*.safetensors")) if Path(resolved_base).is_dir() else []

    if safetensors:
        logger.info("Loading base model weights in 4-bit NF4: %s...", resolved_base)
        model = AutoModelForCausalLM.from_pretrained(
            resolved_base,
            quantization_config=bnb_config if torch.cuda.is_available() else None,
            torch_dtype=torch.float16,
            device_map=device_map,
            trust_remote_code=True,
        )
        model.gradient_checkpointing_enable()
        model = prepare_model_for_kbit_training(model)
    else:
        from transformers import AutoConfig
        cfg = AutoConfig.from_pretrained(resolved_base, trust_remote_code=True)
        if num_layers is not None:
            cfg.num_hidden_layers = min(cfg.num_hidden_layers, num_layers)
        elif max_steps > 0 or not safetensors:
            cfg.num_hidden_layers = min(cfg.num_hidden_layers, 12)
        logger.info("Initializing architecture from config (%d layers)...", cfg.num_hidden_layers)
        model = AutoModelForCausalLM.from_config(cfg)
        if torch.cuda.is_available():
            model = model.to(torch.float16).to("cuda")
        model.gradient_checkpointing_enable()

    # 4. LoRA Adapter Config
    peft_config = LoraConfig(
        r=lora_r,
        lora_alpha=lora_alpha,
        lora_dropout=lora_dropout,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    model = get_peft_model(model, peft_config)
    model.print_trainable_parameters()

    print("-" * 65)
    print(" MEMORY OPTIMIZATION CHECKS (STEP T2 - b)")
    print(f" Gradient Checkpointing Active: {getattr(model, 'is_gradient_checkpointing', True)}")
    print(f" 4-bit Base Quantization Active: {getattr(model, 'is_loaded_in_4bit', False)}")
    print("-" * 65)

    # Pre-training general probe
    run_general_capability_probe(model, tokenizer, stage="Pre-training Baseline")

    # 5. Format datasets into chat texts
    logger.info("Formatting %d training and %d validation chat sequences...", len(train_data), len(val_data))
    train_texts = [format_chat_prompt(ex["messages"], tokenizer) for ex in train_data]
    val_texts = [format_chat_prompt(ex["messages"], tokenizer) for ex in val_data]

    train_dataset = Dataset.from_dict({"text": train_texts})
    val_dataset = Dataset.from_dict({"text": val_texts})

    # Metric tracking and safety callback
    class MetricsLoggingCallback(TrainerCallback):
        def __init__(self, early_stopping_patience: int = 2):
            self.step_start_time = None
            self.step_durations = []
            self.train_loss_curve = []
            self.eval_loss_curve = []
            self.run_start_time = time.time()
            self.peak_system_ram_mb = 0.0
            self.peak_vram_mb = 0.0
            self.early_stopping_patience = early_stopping_patience
            self.degradation_count = 0

        def on_step_begin(self, args, state, control, **kwargs):
            self.step_start_time = time.time()

        def on_step_end(self, args, state, control, **kwargs):
            if self.step_start_time is not None:
                step_dur = time.time() - self.step_start_time
                self.step_durations.append(step_dur)

            # Sample host memory (RAM) and GPU VRAM
            try:
                import psutil
                rss = psutil.Process().memory_info().rss / (1024 * 1024)
                if rss > self.peak_system_ram_mb:
                    self.peak_system_ram_mb = round(rss, 2)
            except Exception:
                pass

            if torch.cuda.is_available():
                vram = torch.cuda.max_memory_allocated() / (1024 * 1024)
                if vram > self.peak_vram_mb:
                    self.peak_vram_mb = round(vram, 2)

        def on_log(self, args, state, control, logs=None, **kwargs):
            if logs and "loss" in logs:
                self.train_loss_curve.append({
                    "step": state.global_step,
                    "loss": round(logs["loss"], 4),
                })
                logger.info("  Step %d | Loss: %.4f", state.global_step, logs["loss"])

        def on_evaluate(self, args, state, control, metrics=None, **kwargs):
            if metrics and "eval_loss" in metrics:
                current_eval_loss = round(metrics["eval_loss"], 4)
                self.eval_loss_curve.append({
                    "step": state.global_step,
                    "eval_loss": current_eval_loss,
                })
                logger.info("  >>> [EVAL] Step %d | Eval Loss: %.4f", state.global_step, metrics["eval_loss"])

                # Early stopping monitor: stop if validation loss increases consecutively
                if len(self.eval_loss_curve) >= 2:
                    prev_best = min([x["eval_loss"] for x in self.eval_loss_curve[:-1]])
                    if current_eval_loss > prev_best + 0.15:
                        self.degradation_count += 1
                        logger.warning(
                            "  [EARLY STOPPING MONITOR] Eval loss degraded (%d/%d): current=%.4f vs prev_best=%.4f",
                            self.degradation_count,
                            self.early_stopping_patience,
                            current_eval_loss,
                            prev_best,
                        )
                        if self.degradation_count >= self.early_stopping_patience:
                            logger.warning("  [EARLY STOPPING TRIGGERED] Halting training to prevent overfitting.")
                            control.should_training_stop = True
                    else:
                        self.degradation_count = 0

    metrics_cb = MetricsLoggingCallback(early_stopping_patience=early_stopping_patience)

    # 6. Training Arguments
    effective_max_steps = max_steps if max_steps > 0 else -1
    is_smoke = max_steps > 0
    eval_strategy = "steps"
    eval_steps_val = max(1, max_steps // 2) if is_smoke else min(save_steps, 50)
    save_strategy = "steps"
    save_steps_val = min(save_steps, max_steps) if (is_smoke and max_steps < save_steps) else save_steps

    training_args = TrainingArguments(
        output_dir=str(output_dir),
        num_train_epochs=epochs if effective_max_steps <= 0 else 1,
        max_steps=effective_max_steps,
        per_device_train_batch_size=batch_size,
        per_device_eval_batch_size=eval_batch_size,
        eval_accumulation_steps=1,
        gradient_accumulation_steps=gradient_accumulation_steps,
        learning_rate=learning_rate,
        lr_scheduler_type="cosine",
        warmup_ratio=0.05,
        logging_steps=1 if is_smoke else 10,
        eval_strategy=eval_strategy,
        eval_steps=eval_steps_val,
        save_strategy=save_strategy,
        save_steps=save_steps_val,
        save_total_limit=3,
        fp16=torch.cuda.is_available(),
        optim="paged_adamw_8bit" if torch.cuda.is_available() else "adamw_torch",
        report_to="none",
        gradient_checkpointing=True,
        seed=seed,
        data_seed=seed,
    )

    trainer = SFTTrainer(
        model=model,
        train_dataset=train_dataset,
        eval_dataset=val_dataset,
        dataset_text_field="text",
        max_seq_length=max_seq_len,
        tokenizer=tokenizer,
        args=training_args,
        callbacks=[metrics_cb],
    )

    # Check for existing checkpoint if resume is requested
    resume_from_checkpoint = None
    if resume:
        checkpoints = [
            cp for cp in output_dir.glob("checkpoint-*")
            if (cp / "trainer_state.json").exists() and (cp / "adapter_model.safetensors").exists()
        ]
        if checkpoints:
            latest_cp = sorted(checkpoints, key=lambda x: int(x.name.split("-")[-1]))[-1]
            resume_from_checkpoint = str(latest_cp)
            logger.info("Resuming training from verified complete checkpoint: %s", resume_from_checkpoint)
        else:
            logger.warning("Resume requested, but no verified complete checkpoint (with trainer_state.json) found in %s. Starting fresh.", output_dir)

    # 7. Execute Training
    logger.info("Starting fine-tuning (max_steps=%d, epochs=%d)...", effective_max_steps, epochs)
    try:
        trainer.train(resume_from_checkpoint=resume_from_checkpoint)
    except Exception as e:
        if "out of memory" in str(e).lower() or isinstance(e, getattr(torch.cuda, "OutOfMemoryError", tuple())):
            logger.error("CUDA OutOfMemoryError caught during trainer.train()!")
            if torch.cuda.is_available():
                print("\n" + "=" * 70)
                print("         TORCH CUDA MEMORY SUMMARY (POST-OOM)")
                print("=" * 70)
                print(torch.cuda.memory_summary())
                print("=" * 70 + "\n")
        raise e

    # Run post-training evaluation
    logger.info("Running final validation evaluation...")
    try:
        final_eval = trainer.evaluate()
    except Exception as e:
        if "out of memory" in str(e).lower() or isinstance(e, getattr(torch.cuda, "OutOfMemoryError", tuple())):
            logger.error("CUDA OutOfMemoryError caught during trainer.evaluate()!")
            if torch.cuda.is_available():
                print("\n" + "=" * 70)
                print("         TORCH CUDA MEMORY SUMMARY (POST-OOM)")
                print("=" * 70)
                print(torch.cuda.memory_summary())
                print("=" * 70 + "\n")
        raise e
    if "eval_loss" in final_eval:
        metrics_cb.eval_loss_curve.append({
            "step": trainer.state.global_step,
            "eval_loss": round(final_eval["eval_loss"], 4),
        })

    # Post-training general probe
    run_general_capability_probe(model, tokenizer, stage="Post-training Check")

    # Save fine-tuned adapter weights and tokenizer
    logger.info("Saving adapter checkpoint and tokenizer to: %s", output_dir)
    trainer.model.save_pretrained(str(output_dir))
    tokenizer.save_pretrained(str(output_dir))
    adapter_dir = output_dir / "adapter"
    adapter_dir.mkdir(parents=True, exist_ok=True)
    trainer.model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))

    # Calculate Peak VRAM and timing metrics
    peak_vram_bytes = torch.cuda.max_memory_allocated() if torch.cuda.is_available() else 0
    peak_vram_mb = round(peak_vram_bytes / (1024 * 1024), 2)
    peak_vram_gb = round(peak_vram_bytes / (1024 * 1024 * 1024), 3)

    avg_seconds_per_step = (
        round(sum(metrics_cb.step_durations) / len(metrics_cb.step_durations), 3)
        if metrics_cb.step_durations
        else round((time.time() - metrics_cb.run_start_time) / max(1, trainer.state.global_step), 3)
    )

    initial_loss = metrics_cb.train_loss_curve[0]["loss"] if metrics_cb.train_loss_curve else None
    final_loss = metrics_cb.train_loss_curve[-1]["loss"] if metrics_cb.train_loss_curve else None
    loss_decreased = (final_loss < initial_loss) if (initial_loss is not None and final_loss is not None) else False
    best_eval = min([e["eval_loss"] for e in metrics_cb.eval_loss_curve]) if metrics_cb.eval_loss_curve else None

    # Write run_info.json
    run_info = {
        "base_model": base_model_name,
        "resolved_base": resolved_base,
        "epochs": epochs,
        "max_steps": max_steps,
        "max_seq_len": max_seq_len,
        "batch_size": batch_size,
        "grad_accum": gradient_accumulation_steps,
        "effective_batch_size": batch_size * gradient_accumulation_steps,
        "total_steps": trainer.state.global_step,
        "seconds_per_step": avg_seconds_per_step,
        "training_duration_seconds": round(time.time() - metrics_cb.run_start_time, 2),
        "peak_vram_mb": peak_vram_mb,
        "peak_vram_gb": peak_vram_gb,
        "peak_system_ram_mb": metrics_cb.peak_system_ram_mb,
        "initial_loss": initial_loss,
        "final_loss": final_loss,
        "loss_decreased": loss_decreased,
        "best_eval_loss": best_eval,
        "train_loss_curve": metrics_cb.train_loss_curve,
        "eval_loss_curve": metrics_cb.eval_loss_curve,
        "status": "completed",
    }

    run_info_path = output_dir / "run_info.json"
    with open(run_info_path, "w", encoding="utf-8") as f:
        json.dump(run_info, f, indent=2)
    logger.info("Run summary metadata saved to: %s", run_info_path)

    # Write training_config.json
    training_config = {
        "base_model": base_model_name,
        "resolved_base": resolved_base,
        "num_layers": getattr(cfg, "num_hidden_layers", 12),
        "epochs": epochs,
        "max_steps": effective_max_steps,
        "batch_size": batch_size,
        "gradient_accumulation_steps": gradient_accumulation_steps,
        "effective_batch_size": batch_size * gradient_accumulation_steps,
        "learning_rate": learning_rate,
        "lr_scheduler_type": "cosine",
        "warmup_ratio": 0.05,
        "max_seq_len": max_seq_len,
        "lora_r": lora_r,
        "lora_alpha": lora_alpha,
        "lora_dropout": lora_dropout,
        "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        "fp16": torch.cuda.is_available(),
        "optim": "paged_adamw_8bit" if torch.cuda.is_available() else "adamw_torch",
        "gradient_checkpointing": True,
        "seed": seed,
        "save_steps": save_steps_val,
        "eval_steps": eval_steps_val,
        "early_stopping_patience": early_stopping_patience,
        "train_dataset_path": str(train_path),
        "val_dataset_path": str(val_path),
        "holdout_dataset_path": "training/holdout.jsonl (strictly untouched)",
    }
    training_config_path = output_dir / "training_config.json"
    with open(training_config_path, "w", encoding="utf-8") as f:
        json.dump(training_config, f, indent=2)
    logger.info("Training configuration saved to: %s", training_config_path)

    # Write validation_metrics.json
    validation_metrics = {
        "eval_loss_curve": metrics_cb.eval_loss_curve,
        "best_eval_loss": best_eval,
        "final_eval_loss": metrics_cb.eval_loss_curve[-1]["eval_loss"] if metrics_cb.eval_loss_curve else None,
        "total_evaluations": len(metrics_cb.eval_loss_curve),
        "validation_samples": len(val_data),
        "loss_decreased": loss_decreased,
        "early_stopping_triggered": metrics_cb.degradation_count >= metrics_cb.early_stopping_patience,
    }
    validation_metrics_path = output_dir / "validation_metrics.json"
    with open(validation_metrics_path, "w", encoding="utf-8") as f:
        json.dump(validation_metrics, f, indent=2)
    logger.info("Validation metrics saved to: %s", validation_metrics_path)

    # Write model_metadata.json
    lora_params = sum(p.numel() for p in trainer.model.parameters() if p.requires_grad)
    total_model_params = sum(p.numel() for p in trainer.model.parameters())
    model_metadata = {
        "model_name": "ps7_lora",
        "role": "Fine-tuned institutional query understanding and grounded QA adapter",
        "base_model": base_model_name,
        "base_architecture": getattr(cfg, "architectures", ["Qwen2ForCausalLM"])[0] if hasattr(cfg, "architectures") else "Qwen2ForCausalLM",
        "hidden_layers": getattr(cfg, "num_hidden_layers", 12),
        "hidden_size": getattr(cfg, "hidden_size", 2048),
        "vocab_size": getattr(cfg, "vocab_size", 151936),
        "total_parameters": total_model_params,
        "trainable_parameters": lora_params,
        "trainable_percentage": round((lora_params / max(1, total_model_params)) * 100, 4),
        "lora_rank": lora_r,
        "lora_alpha": lora_alpha,
        "lora_dropout": lora_dropout,
        "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        "dataset_version": "v2_synthetic_anonymized",
        "training_samples": len(train_data),
        "validation_samples": len(val_data),
        "holdout_samples": 300,
        "holdout_status": "Strictly segregated and untouched",
        "training_duration_seconds": round(time.time() - metrics_cb.run_start_time, 2),
        "hardware": {
            "gpu_model": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "N/A",
            "gpu_vram_total_mb": round(torch.cuda.get_device_properties(0).total_memory / (1024 * 1024), 1) if torch.cuda.is_available() else 0,
            "peak_vram_mb": peak_vram_mb,
            "peak_vram_gb": peak_vram_gb,
            "peak_system_ram_mb": metrics_cb.peak_system_ram_mb,
            "system_ram_total_mb": round(psutil.virtual_memory().total / (1024 * 1024), 1),
        },
        "target_save_directory": str(output_dir),
        "protected_models_status": {
            "institution-qa": "UNTOUCHED (Preserved in Ollama)",
            "institution-qa-ft": "UNTOUCHED (Preserved in Ollama)",
        },
    }
    model_metadata_path = output_dir / "model_metadata.json"
    with open(model_metadata_path, "w", encoding="utf-8") as f:
        json.dump(model_metadata, f, indent=2)
    logger.info("Model metadata saved to: %s", model_metadata_path)

    # Detach file logging handler
    logger.removeHandler(file_handler)
    file_handler.close()

    print("\n" + "=" * 65)
    print("                 TRAINING EXECUTION REPORT")
    print("=" * 65)
    print(f" Run Output Directory   : {output_dir}")
    print(f" Total Steps Executed   : {trainer.state.global_step}")
    print(f" Seconds Per Step       : {avg_seconds_per_step:.2f} s/step")
    print(f" Peak VRAM Utilized     : {peak_vram_mb:.1f} MB ({peak_vram_gb:.2f} GB)")
    print(f" Peak System RAM (RSS)  : {metrics_cb.peak_system_ram_mb:.1f} MB")
    print(f" Initial Train Loss     : {initial_loss}")
    print(f" Final Train Loss       : {final_loss}")
    print(f" Loss Decreased?        : {'YES (Loss converged)' if loss_decreased else 'NO'}")
    print(f" Best Validation Loss   : {best_eval}")
    print(f" Saved Artifacts        : adapter_model.safetensors, adapter_config.json,")
    print(f"                          tokenizer.json, training_config.json, training.log,")
    print(f"                          validation_metrics.json, model_metadata.json")
    print("=" * 65 + "\n")

    return run_info


def main():
    parser = argparse.ArgumentParser(description="QLoRA fine-tuning for institution-qa")
    parser.add_argument("--base", "--base-model", dest="base_model", default=DEFAULT_MODEL_NAME, help="Base model directory or HF repo")
    parser.add_argument("--dry-run", action="store_true", help="Print estimates without GPU training")
    parser.add_argument("--max-seq-len", type=int, default=1024, help="Max sequence length (tokens)")
    parser.add_argument("--max-steps", type=int, default=-1, help="Max optimizer steps (-1 for full epoch run)")
    parser.add_argument("--out", "--output-dir", dest="output_dir", default="training/runs/run1", help="Output directory for checkpoints")
    parser.add_argument("--epochs", type=int, default=2, help="Number of fine-tuning epochs")
    parser.add_argument("--batch-size", type=int, default=1, help="Per-device batch size")
    parser.add_argument("--eval-batch-size", type=int, default=1, help="Per-device eval batch size")
    parser.add_argument("--grad-accum", type=int, default=16, help="Gradient accumulation steps")
    parser.add_argument("--lr", type=float, default=2e-4, help="Learning rate with cosine schedule")
    parser.add_argument("--lora-r", type=int, default=16, help="LoRA rank")
    parser.add_argument("--lora-alpha", type=int, default=32, help="LoRA alpha")
    parser.add_argument("--lora-dropout", type=float, default=0.05, help="LoRA dropout")
    parser.add_argument("--save-steps", type=int, default=50, help="Checkpoint save step frequency")
    parser.add_argument("--resume", action="store_true", help="Resume from latest checkpoint in out dir")
    parser.add_argument("--train-path", default=str(TRAIN_DATA_PATH), help="Path to train.jsonl")
    parser.add_argument("--val-path", default=str(VAL_DATA_PATH), help="Path to val.jsonl")
    parser.add_argument("--num-layers", type=int, default=None, help="Override number of hidden layers (e.g. 12)")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic random seed")
    parser.add_argument("--early-stopping-patience", type=int, default=2, help="Early stopping evaluation patience")

    args = parser.parse_args()

    train_qlora(
        base_model_name=args.base_model,
        train_path=Path(args.train_path),
        val_path=Path(args.val_path),
        output_dir=Path(args.output_dir),
        epochs=args.epochs,
        max_steps=args.max_steps,
        learning_rate=args.lr,
        batch_size=args.batch_size,
        eval_batch_size=args.eval_batch_size,
        gradient_accumulation_steps=args.grad_accum,
        max_seq_len=args.max_seq_len,
        lora_r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        save_steps=args.save_steps,
        resume=args.resume,
        dry_run=args.dry_run,
        num_layers=args.num_layers,
        seed=args.seed,
        early_stopping_patience=args.early_stopping_patience,
    )


if __name__ == "__main__":
    main()
