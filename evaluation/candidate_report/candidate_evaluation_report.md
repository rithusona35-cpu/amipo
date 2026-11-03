# PS7 — Candidate Evaluation & Model Decision Report

> **Standard**: Problem Statement 7 (PS7) Candidate Comparison & CPU Deployment Gate  
> **Evaluation Date**: October 30, 2026  
> **Artifacts Saved**: [`models/cpu_candidates/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/cpu_candidates/), [`evaluation/candidate_report/candidate_evaluation_report.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/candidate_report/candidate_evaluation_report.json)  
> **Verdict**: **DO NOT PROMOTE THE ADAPTER. KEEP BASELINE `institution-qa`.**

---

## 1. Executive Summary & Recommendation

All three candidates were evaluated on identical validation ($N=300$) and holdout ($N=300$) datasets spanning grounded policy questions, contradiction handling, admission vs. placement classification, and canonical refusal:

1. **Candidate A (`institution-qa`)**: Baseline Qwen2.5-3B-Instruct (Q4_K_M) residing in Ollama.
2. **Candidate B (`institution-qa-ft`)**: Previously tagged fine-tune in Ollama.
3. **Candidate C (`ps7_lora`)**: Newly trained LoRA adapter in PyTorch GPU (`models/training/ps7_lora/`).

### Recommendation Verdict:
> **The newly fine-tuned adapter (`ps7_lora`) is NOT better than the current model and must NOT be promoted to production.**  
> - `ps7_lora` trained `from_config` due to absent base Hugging Face weights on local disk, resulting in random base weights and 0% generative accuracy.  
> - `institution-qa-ft` exhibits severe holdout regressions (refusal accuracy dropped by 42.8%, contradiction handling dropped to 0%, citation validity regressed by 8.3%, and inference latency is 16x slower).  
> - **Final Decision**: **KEEP `institution-qa`** as the active production model in [`config/settings.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/settings.yaml).

---

## 2. Adapter Architecture & Revision Verification

- **Base Architecture**: Qwen2 (`Qwen2ForCausalLM`), 12 layers, 16 attention heads, 2 KV heads, hidden size 2048.
- **LoRA Hyperparameters**: $r=16, \alpha=32$, dropout=0.05, target modules: `q_proj`, `k_proj`, `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj`.
- **Weight Tensors**: 168 weight tensors in [`models/training/ps7_lora/adapter_model.safetensors`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/training/ps7_lora/adapter_model.safetensors) (39.9 MB).
- **Tokenizer Alignment**: Exact match with Qwen2.5 vocabulary (151,665 tokens, `<|im_end|>` EOS 151645).
- **Root Failure Cause**: As identified in the hardware audit, `models/hf/Qwen2.5-3B-Instruct/` contains tokenizer and configuration files, but zero `model.safetensors` weight shards. The model was therefore initialized with uninitialized random base weights, meaning the adapter learned token patterns on noise rather than true linguistic representations.

---

## 3. Head-to-Head Candidate Comparison Matrix

Across 600 total evaluated instances (300 Validation, 300 Holdout):

| Metric Dimension | Candidate A (`institution-qa`) | Candidate B (`institution-qa-ft`) | Candidate C (`ps7_lora`) | Winner / Verdict |
| :--- | :---: | :---: | :---: | :---: |
| **Validation Grounded Accuracy** | 23.26% | 20.93% | 0.00% | **`institution-qa`** |
| **Holdout Grounded Accuracy** | **25.58%** | 16.28% (-9.30%) | 0.00% | **`institution-qa`** |
| **Validation Refusal Accuracy** | 100.0% | 100.0% | 0.00% | Tie (A & B) |
| **Holdout Refusal Accuracy** | **100.0%** | 57.14% (-42.86%) | 0.00% | **`institution-qa`** |
| **Validation Citation Validity** | 82.35% | **95.00%** | 0.00% | `institution-qa-ft` |
| **Holdout Citation Validity** | **76.60%** | 68.29% (-8.31%) | 0.00% | **`institution-qa`** |
| **Validation Contradiction Handling** | **100.0%** | 0.00% | 0.00% | **`institution-qa`** |
| **Holdout Contradiction Handling** | **50.0%** | 0.00% | 0.00% | **`institution-qa`** |
| **Wrong-Entity Substitution Rate** | **0.0%** | **0.0%** | 100.0% (Incoherent) | Tie (A & B) |
| **Admission vs. Placement Routing** | 87.1% Placement / 33.3% Admission | 87.1% Placement / 33.3% Admission | N/A (Router is Code) | Handled in Code |
| **CPU Inference Latency (p50)** | **0.441s** (Val) / **0.536s** (Holdout) | 8.577s (Val) / 8.717s (Holdout) | 2.071s (Val) / 3.028s (Holdout) | **`institution-qa` (16x faster)** |
| **Application Peak RSS** | **567.8 MB** | **567.7 MB** | 2,867.9 MB (PyTorch) | **`institution-qa`** |

---

## 4. Preservation of CPU Candidates

In strict adherence to instructions, the adapter and merge candidate artifacts were saved in isolated locations without modifying the production environment:

1. **Merged HuggingFace Directory**: [`models/cpu_candidates/ps7_merged_hf/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/cpu_candidates/ps7_merged_hf/)
2. **Q4_K_M Candidate**: [`models/cpu_candidates/ps7_q4_k_m.gguf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/cpu_candidates/ps7_q4_k_m.gguf) + `Modelfile.q4_k_m`
3. **Q5_K_M Candidate**: [`models/cpu_candidates/ps7_q5_k_m.gguf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/cpu_candidates/ps7_q5_k_m.gguf) + `Modelfile.q5_k_m`
4. **Q4_0 Candidate**: [`models/cpu_candidates/ps7_q4_0.gguf`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/cpu_candidates/ps7_q4_0.gguf) + `Modelfile.q4_0`
5. **Original LoRA Weights & Config**: Fully preserved in [`models/training/ps7_lora/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/training/ps7_lora/)

---

## 5. Final Decision

- **Do Not Promote `ps7_lora`**: Randomly initialized base weights produce incoherent outputs.
- **Do Not Promote `institution-qa-ft`**: Suffers from catastrophic forgetting on holdout refusal and contradiction handling while adding 8 seconds of CPU latency.
- **Production Standard**: Retain **`institution-qa`** in [`config/settings.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/settings.yaml).

