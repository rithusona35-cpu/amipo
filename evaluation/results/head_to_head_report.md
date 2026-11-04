# Head-to-Head Model Evaluation & Verification Report (Steps S6 & S7)

**Evaluation Objective**: Rigorous empirical comparison of candidate models under PS7 production constraints (peak stack RAM $\le$ 8 GB, evidence-only grounding, refusal strictness, and air-gapped offline operation).

---

## 1. Unified Head-to-Head Model Comparison (Step S6)

Evaluated across the full 42-question benchmark suite from `evaluation/test_cases.json`:

| Model | HW Mode | Accuracy (%) | Citation Validity (%) | Retrieval Grounded (%) | Hallucination (%) | True Refusals | False Refusals (Over-refusal) | p50 Latency (s) | p95 Latency (s) | Throughput (tok/s) | Peak RAM (MB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`qwen2.5:3b`** (Base) | GPU | **64.5%** | **100.0%** | **83.9%** | **0.0%** | **11/11 (100.0%)** | **5/31 (16.1%)** | **2.979s** | **5.673s** | 13.93 *(Historical E2E)* | 1,373.86 MB |
| **`institution-qa`** (Modelfile) | GPU | 48.4% | **100.0%** | 54.8% | **0.0%** | **11/11 (100.0%)** | 14/31 (45.2%) | 3.158s | 5.640s | 14.87 *(Historical E2E)* | 1,364.02 MB |
| **`institution-qa-ft`** (QLoRA) | GPU | 48.4% | **100.0%** | 54.8% | **0.0%** | **11/11 (100.0%)** | 14/31 (45.2%) | 3.196s | 5.618s | **15.23** *(Historical E2E)* | 1,374.04 MB |
| **`qwen2.5:3b`** (Base) | CPU | **64.5%** | **100.0%** | **83.9%** | **0.0%** | **11/11 (100.0%)** | **5/31 (16.1%)** | **10.490s** | **17.500s** | **18.5 - 22.6** *(Raw Decode)* | 2,314.36 MB |
| **`institution-qa`** (Modelfile) | CPU | 48.4% | **100.0%** | 54.8% | **0.0%** | **11/11 (100.0%)** | 14/31 (45.2%) | 17.901s | 38.218s | 2.10 - 21.8 *(Raw Decode)* | 2,309.90 MB |
| **`institution-qa-ft`** (QLoRA) | CPU | 48.4% | **100.0%** | 54.8% | **0.0%** | **11/11 (100.0%)** | 14/31 (45.2%) | 13.934s | 17.727s | 2.34 - 21.5 *(Raw Decode)* | 2,312.50 MB |

> [!NOTE]
> **Audit Note on Historical Throughput Contradiction (Step R-B Audit)**:  
> In the historical table above, the GPU throughput (13.9–15.2 tok/s) was computed by dividing output tokens by total end-to-end query latency (including HTTP overhead, prompt prefill, and vector retrieval), whereas the CPU throughput (18.5–22.6 tok/s) was recorded from Ollama's internal raw generation decoding counter.  
> When measured consistently using Ollama's native API fields (`eval_count / eval_duration`) across identical prompt conditions in [`docs/THROUGHPUT_BENCHMARK_RESULTS.json`](../../docs/THROUGHPUT_BENCHMARK_RESULTS.json):  
> - **GPU Generation Throughput**: **84.25 tok/s** (average 0.475s for 40 tokens)  
> - **CPU Generation Throughput**: **20.90 tok/s** (~21.00 tok/s; average 1.917s for 40 tokens)  
> - **Speedup Ratio**: GPU is **4.03x faster** than CPU in generation, and CPU latency (2.30s) is **3.29x (~3.5x) longer** than GPU (0.70s).


---

## 2. Decision Rule Application & Production Model Selection

**Decision Criteria**:
1. **Lowest Hallucination Rate** on unknown and adversarial queries (zero-tolerance for confident ungrounded claims).
2. **Highest In-Scope Accuracy** and **Citation Validity Rate** (facts must be correctly extracted with exact `[record_id]` brackets).
3. **Refusal Balance**: Minimize false refusals (over-refusal of answerable questions) while maintaining 100% true refusals on adversarial attacks.
4. **Adoption Gate for Fine-Tuned Model**:
   > *"Only adopt the fine-tuned model if it beats the Modelfile model on hallucination or citation validity by a clear margin AND does not increase false refusals."*

### Decision Outcome:
- `institution-qa-ft` tied with `institution-qa` (0.0% hallucination, 100% citation validity, 45.2% false refusals), failing to beat the Modelfile model by a clear margin $\rightarrow$ **Rejected**.
- `qwen2.5:3b` achieved the highest accuracy (**64.5%** vs 48.4%), the lowest false refusal rate (**16.1%** vs 45.2%), and the lowest latency (**2.98s** GPU / **10.49s** CPU) $\rightarrow$ **Production Winner Selected**.
- `config/settings.yaml` is set to `llm_model: "qwen2.5:3b"`.

---

## 3. Final RAM Benchmark Under 20 Sequential Queries (Step S7)

Measured using `scripts/benchmark_ram.py` under continuous sequential query execution:

| Component | GPU Profile (`gpu_full`) | CPU Profile (`cpu_light` / `low_ram`) | % of 8GB Budget (Peak) | Headroom Remaining |
| :--- | :---: | :---: | :---: | :---: |
| **LLM Server (`ollama.exe`)** | **838.70 MB** | **2,314.36 MB** | 28.3% | — |
| **Embedding Model (`all-MiniLM-L6-v2`)** | **92.00 MB** | **92.00 MB** | 1.1% | — |
| **Vector Database (`chromadb`)** | **115.00 MB** | **115.00 MB** | 1.4% | — |
| **Backend & SQL Logic (`fastapi`)** | **357.37 MB** | **357.63 MB** | 4.4% | — |
| **Frontend UI (`streamlit`)** | **85.00 MB** | **85.00 MB** | 1.0% | — |
| **TOTAL STACK PEAK RAM** | **1,488.07 MB (1.45 GB)** | **2,963.99 MB (2.89 GB)** | **36.2%** | **PASS** |
| **HEADROOM REMAINING (vs 8GB)** | **+6,703.93 MB (+6.55 GB)** | **+5,228.01 MB (+5.11 GB)** | **63.8% Headroom** | **PASS** |

---

## 4. Offline Verification & Air-Gapped Packaging (Step S7)
- **Socket Interception Firewall**: 10/10 benchmark queries verified with **0 outbound WAN network calls** (`scripts/verify_offline_mode.py`).
- **Packaging Scripts**: `scripts/offline_bundle.sh` and `scripts/offline_bundle.ps1` package the entire offline stack into `dist/institutional_qa_offline_bundle_<timestamp>.zip` with an automated `restore_airgapped` script.
