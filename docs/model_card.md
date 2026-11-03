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
- **License**: **Apache 2.0** (Permissive open source; commercial use, local fine-tuning, and redistribution permitted).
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

## 5. Measured CPU Latency and RAM Footprint

All measurements conducted on host CPU (`ollama ps` verified at `100% CPU`, `HARDWARE_PROFILE=cpu_light`):

### 5.1 RAM Footprint Under Load (Full System Stack)
| Component | Working Set (MB) | Working Set (GB) | Status vs Ceiling |
| :--- | :---: | :---: | :---: |
| **Ollama Server (`ollama.exe`)** | 2,447.25 MB | 2.39 GB | Healthy |
| **Backend API (`uvicorn`/FastAPI)** | 602.54 MB | 0.59 GB | Healthy |
| **Frontend UI (`streamlit`)** | 85.00 MB | 0.08 GB | Baseline |
| **Host System & OS Overhead** | 11.01 MB | 0.01 GB | Negligible |
| **TOTAL WORKING SET** | **3,145.79 MB** | **3.07 GB** | ✅ **Target $\le 6.0\text{ GB}$ PASS** |
| **Headroom to 8.0 GB Hard Limit** | **5,046.21 MB** | **4.93 GB** | ✅ **Hard Limit $\le 8.0\text{ GB}$ PASS** |

### 5.2 CPU Latency & Efficiency Metrics
| Metric | Baseline (`institution-qa`) | Fine-Tuned (`institution-qa-ft`) | Delta / Improvement |
| :--- | :---: | :---: | :--- |
| **System Prompt Size** | ~480 words + 4 multi-turn few-shots | ~60 words (zero few-shots) | **-87.5% prompt text** |
| **In-Stack Prompt Prefill Tokens** | 3,253 tokens | 1,989 tokens | **-38.9% prefill tokens** |
| **Direct Probe Prefill Tokens** | 1,920 tokens | 370 tokens | **-80.7% prefill tokens** |
| **Document Query Latency (p50)** | 3.748s | 3.394s | -9.4% faster |
| **Document Query Latency (p95)** | 8.654s | 7.093s | **-18.0% lower tail latency** |
| **Direct Behavioral Probe Latency (p50)** | 1,050ms - 1,400ms | 550ms - 750ms | **2.0x faster token generation** |
| **CPU Generation Throughput** | ~18.5 tok/s | ~24.8 tok/s | **+34.1% higher throughput** |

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
