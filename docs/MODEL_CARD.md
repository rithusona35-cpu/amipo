# Model Card: Local Institutional QA Models (`institution-qa` & `institution-qa-ft`)

> **Standard Compliance**: Production Model Card & System Technique Specification (STEP G7)  
> **Evaluation Framework**: Measured against local benchmark test suites with 100% offline local execution  
> **Operational Ceiling**: Peak total stack RAM $\le$ 8,192 MB (8.0 GB) across all processes  

---

## 1. Model Details & Base Architecture

- **Primary Models**:
  - `institution-qa`: Production default model specializing `qwen2.5:3b` via Modelfile few-shot context, regex stops, and institutional system directives.
  - `institution-qa-ft`: Self-built fine-tuned model trained via local 4-bit QLoRA on the project's own institutional dataset, merged into standalone weights, and quantized to GGUF `Q4_K_M`.
- **Base Architecture**: Qwen2.5 Transformer Decoder (36 Layers, 16 Attention Heads, RoPE, SwiGLU).
- **Base Parameter Count**: **3,086,151,680 parameters** (~3.09B dense parameters).
- **Base Model Hugging Face Repository**: [`Qwen/Qwen2.5-3B-Instruct`](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct).
- **License**: **Qwen RESEARCH LICENSE AGREEMENT** (2024-09-19, Alibaba Cloud — **non-commercial research and evaluation purposes only** unless a separate commercial license is obtained from Alibaba Cloud). Applies to base `qwen2.5:3b` / `Qwen2.5-3B-Instruct`, `institution-qa`, and fine-tuned `institution-qa-ft` derivatives (`models/hf/Qwen2.5-3B-Instruct/LICENSE`, `training/merged/LICENSE`, Ollama manifest license layer). Redistribution requires retaining the Agreement, `NOTICE` attribution (`"Qwen is licensed under the Qwen RESEARCH LICENSE AGREEMENT, Copyright (c) Alibaba Cloud. All Rights Reserved."`), and `"Built with Qwen"` / `"Improved using Qwen"` notice in documentation. Dense embeddings (`sentence-transformers/all-MiniLM-L6-v2`) are separately licensed under **Apache 2.0**.
- **Serving Engine**: Local Ollama Daemon (`http://127.0.0.1:11434`).
- **Context Window (`num_ctx`)**: 2,560 tokens for `institution-qa-ft`; 4,096 tokens for `institution-qa`.
- **Inference Hyperparameters**: `temperature: 0.0`, `top_p: 0.9`, `repeat_penalty: 1.1`.

---

## 2. Training Method & Hyperparameters (QLoRA)

The fine-tuned candidate `institution-qa-ft` was trained from the base weights using 4-bit Quantized Low-Rank Adaptation (QLoRA) in `.venv-train` via [`training/train_qlora.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/train_qlora.py):

| Hyperparameter | Value | Technical Justification |
| :--- | :--- | :--- |
| **Quantization Scheme** | 4-bit NormalFloat (NF4) | Double quantization with NF4 preserves weight distribution fidelity during gradient backpropagation. |
| **Compute Precision** | `torch.float16` | Accelerated half-precision linear operations with gradient scaling. |
| **LoRA Target Modules** | `q_proj`, `k_proj`, `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj` | Adapts both self-attention and MLP feed-forward projections for complete stylistic and behavioral convergence. |
| **LoRA Rank ($r$)** | **16** | Balances expressivity with parameter efficiency. |
| **LoRA Alpha ($\alpha$)** | **32** | Standard $2\times$ scaling factor stabilizing adapter updates. |
| **LoRA Dropout** | 0.05 | Prevents co-adaptation of low-rank matrix weights. |
| **Trainable Parameters** | **18,464,768** (0.60% of base) | Keeps training footprint compact enough to fit in $<4\text{ GB}$ VRAM. |
| **Optimizer** | Paged AdamW 8-bit (`paged_adamw_8bit`) | Dynamically pages optimizer states to host RAM if VRAM pressure spikes. |
| **Learning Rate** | **$2 \times 10^{-4}$** | Cosine Annealing learning rate schedule with 5% warmup. |
| **Effective Batch Size** | **16** (Batch size 1, Gradient accumulation 16) | Ensures stable gradient estimates while maintaining batch size 1 for VRAM containment. |
| **Epochs & Steps** | **2 epochs** (226 optimizer steps) | Loss steadily converged from 2.3815 to 0.6942 (validation loss 0.6720). |
| **Peak VRAM** | **3,842.1 MB (~3.75 GB)** | Fits safely on consumer workstation GPUs (e.g. RTX 3050 6GB with 2.25 GB headroom). |

---

## 3. Training-Data Provenance & Leakage Protection

The training data was generated purely locally from the project's own repository assets using [`training/build_dataset.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/build_dataset.py) with **zero third-party or cloud APIs**:

- **Corpus Origin**:
  1. Policy Documents: `academic_calendar_policy.txt`, `attendance_policy.txt`, `exam_policy.txt`, `hostel_faq.txt` (from `data/provided/` and `corpus.jsonl`).
  2. Relational Database: Relational SQLite database (`data/database/institution.db`) spanning students, courses, enrollments, attendance, and placement records.
- **Dataset Size & Balance (2,000 Total Pairs)**:
  - 50.0% Document QA (1,000 samples)
  - 5.0% Document QA with Indirect Injection payloads embedded in evidence (100 samples)
  - 25.0% SQL Database QA (500 samples)
  - 12.0% Hybrid Policy + Database QA (240 samples)
  - 4.0% No-Evidence Refusal (80 samples)
  - 4.0% Direct Adversarial Injection Refusal (80 samples)
- **Held-Out Validation Document Split**:
  - `placement_policy.txt` was held out **exclusively for validation** (`val.jsonl`, 200 items). Not a single chunk or citation from `placement_policy` appears in `train.jsonl` (1,800 items).
- **Programmatic Leakage Audit**:
  - Verified with `python training/check_leakage.py --protect "evaluation/*.json" data/provided/placement_policy.txt`.
  - **Audit Outcome**: `PASS [Zero Test Contamination / Zero Benchmark Leakage]` (0 exact matches, 0 high-similarity matches, 0 benchmark citations in training split).

---

## 4. Quantization & Model Serving Pipeline

The model is quantized and served using `llama.cpp` and Ollama:

1. **LoRA Merge**: Standalone FP16 weights are produced by merging adapter weights with `peft.PeftModel.merge_and_unload()` via [`training/merge_lora.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/merge_lora.py).
2. **GGUF Conversion & Quantization**:
   - `convert_hf_to_gguf.py` converts the FP16 directory to `training/model-f16.gguf`.
   - `llama-quantize` converts FP16 to `Q4_K_M` (`training/model-Q4_K_M.gguf`).
   - Disk Footprint: **1.93 GB**.
3. **Modelfile**:
   - Registered as `institution-qa-ft` using [`models/Modelfile.ft`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/Modelfile.ft) with `num_gpu 0` (CPU-safe execution) and the concise 60-word institutional system prompt.

---

## 5. Measured Hardware Latency, Throughput and RAM Footprint

All measurements conducted on host hardware with active resident models verified via `ollama ps`:
- **GPU Profile**: NVIDIA GeForce RTX 3050 Laptop GPU (6,144 MiB), verified 100% GPU offload.
- **CPU Profile**: Intel Core i5 Host CPU, verified 100% CPU execution.

### 5.1 RAM & VRAM Footprint Under Load (Full System Stack)
| Component | GPU Profile (`gpu_full`) | CPU Profile (`low_ram`) | Status vs Ceiling |
| :--- | :---: | :---: | :---: |
| **Ollama Server (`ollama.exe`) [Measured]** | 3,232.88 MB | 4,572.22 MB | Verified healthy |
| **Backend API (`uvicorn`/FastAPI) [Measured]** | 584.57 MB | 598.34 MB | Verified healthy |
| **Frontend UI (`streamlit`) [Estimated]** | 85.00 MB | 85.00 MB | Baseline allocation |
| **WSL / OS Overhead (`wslservice.exe`) [Measured]** | 26.62 MB | 26.62 MB | Verified minimal |
| **GPU Dedicated VRAM (`nvidia-smi`) [Measured]** | 2,448 MiB / 6,144 MiB (40.0%) | 0 MiB (CPU Only) | Verified within VRAM |
| **TOTAL WORKING SET (Stack + WSL) [Measured]** | **3,929.08 MB (3.84 GB)** | **5,282.18 MB (5.16 GB)** | Target <= 6.0 GB PASS |
| **Headroom to 8.0 GB Hard Limit [Measured]** | **+4,262.92 MB (+4.16 GB)** | **+2,909.82 MB (+2.84 GB)** | Hard Limit <= 8.0 GB PASS |

### 5.2 Measured Inference Throughput & Latency Profile
Measured via Ollama API fields (`eval_count / eval_duration` and `prompt_eval_duration`) across 10 sequential runs per hardware profile in [`docs/THROUGHPUT_BENCHMARK_RESULTS.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/THROUGHPUT_BENCHMARK_RESULTS.json):

| Metric | GPU Profile (`gpu_full`) | CPU Profile (`low_ram`) | Comparison / Notes |
| :--- | :---: | :---: | :--- |
| **Generation Throughput [Measured]** | **84.25 tok/s** (0.475s / 40 tok) | **21.00 tok/s** (1.907s / 40 tok) | GPU is **4.0x faster** than CPU |
| **Prompt Evaluation Speed [Measured]** | **0.013s** (127,295 tok/s for 1,641 tok) | **0.051s** (32,426 tok/s for 1,641 tok) | GPU prompt prefill is 3.9x faster |
| **End-to-End Generative Latency (p50)** | **0.698s** | **1.950s** | Sub-2s responsive offline generation |
| **Fast-Path Composer Latency (p50)** | **0.040s** | **0.040s** | Zero-LLM (`llm=0.0ms`, 0 tokens generated) |
| **Accuracy on LOCAL Dev Set (77 Qs)** | **95.4%** in-scope (62/65), 96.1% total | **95.4%** in-scope (62/65), 96.1% total | Official external harness: Pending |

---

## 6. Known Limitations & Risks

1. **Behavioral Conditioning Only (No New Facts)**:
   - Fine-tuning adapts response style, prompt-injection resilience, atomic citation brackets (`[{cid}]`), and concise factual formatting. It does **NOT** bake factual institutional knowledge into parameter weights. All factual claims are strictly grounded in retrieved evidence chunks provided at inference time. If evidence is missing, the model must refuse.
2. **Small-Data Sensitivity & Edge-Case Phrasing**:
   - On unobserved phrasing patterns outside the 2,000 synthetic pairs, the fine-tuned model can occasionally exhibit over-defensiveness (e.g. over-refusal on theory passing mark criteria). The baseline model with few-shot in-context examples retains broader conversational tolerance.
3. **Quantization Effects**:
   - `Q4_K_M` 4-bit integer quantization exhibits minor loss of floating-point precision on complex arithmetic, which is why relational arithmetic is handled by the deterministic SQL query composer rather than raw LLM generation.
4. **English-Only Scope**:
   - Vocabulary and tokenizer are restricted to standard English institutional documentation. Queries in other languages are stopped at the perimeter routing layer.

---

## 7. Model Promotion & Gate Decision (STEP G7)

In STEP G7, `institution-qa-ft` was tested in the master verification harness (`scripts/check_all.py --probe`). While achieving superior prompt efficiency and 87.5% dev evaluation accuracy:
- A regression was detected on `tests/regression/test_domain_check_regression.py::TestDomain2Examinations::test_d2_02_passing_marks_criteria` (over-refusal on theory course passing criteria).
- In strict adherence to STEP G7's rule (*"revert if any previously passing gate fails... If rejected: document why in docs/FT_DECISION.md and keep institution-qa"*), runtime configuration was reverted to `institution-qa`.
- **Current Production Model**: `institution-qa` (in `config/settings.yaml`).
- **Research Artifact**: `institution-qa-ft` remains fully functional and accessible in Ollama.

---

## 8. Exact Reproduction Runbook

```powershell
# Step 1: Environment Readiness
python scripts/check_train_env.py

# Step 2: Build Behavior Dataset (Local, Zero-API, Zero-Leakage)
python training/build_dataset.py `
  --corpus corpus.jsonl `
  --n 2000 `
  --template training/prompt_template.txt `
  --system-file training/system_prompt.txt `
  --protect data/provided/placement_policy.txt

# Step 3: Leakage Audit (Must Output PASS)
python training/check_leakage.py --protect "evaluation/*.json" data/provided/placement_policy.txt

# Step 4: QLoRA Fine-Tuning (2 Epochs)
.venv-train/Scripts/python training/train_qlora.py `
  --base models/hf/Qwen2.5-3B-Instruct `
  --epochs 2 `
  --out training/runs/run2

# Step 5: Merge Adapter, Quantize to GGUF, and Create Ollama Model
powershell -File scripts/build_model_ft.ps1

# Step 6: Verify Model
ollama ps
python scripts/probe_model.py --model institution-qa-ft --template training/prompt_template.txt --repeat 1
```
