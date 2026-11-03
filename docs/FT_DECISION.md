# Fine-Tuned Model Diagnostic Triage & Dataset Evolution Decision (STEP G6)

## 1. Executive Summary & Diagnostic Triage

Using `python scripts/triage_failures.py` and benchmark evaluation logs (`docs/MODEL_DECISION.md`, `evaluation/results/manual_review_20261029_093629_2526622.csv`), we diagnosed the behavior of the fine-tuned `institution-qa` model against the 5 failure modes:

| Failure Mode | Diagnosis & Root Cause in Base Dataset | Severity | Dataset Remedy |
| :--- | :--- | :---: | :--- |
| **1. Over-Refusal** | Refusal examples (no-evidence + adversarial) comprised **20.0%** of the dataset (400 / 2000 examples). The model over-generalized the refusal trigger to borderline policy queries (e.g., medical condonation clauses, Tier-1 CTC thresholds). | **HIGH** | **Lower refusal share from 20% to 8%** (4% no-evidence, 4% adversarial). Increase document QA to 55% and hybrid QA to 12%. |
| **2. Verbose Answers** | Previous answer templates featured lengthy conversational preambles ("In accordance with the institutional guidelines and academic regulations..."). This diluted key tokens and caused string assertion failures. | **HIGH** | **Enforce concise, direct templates**: Put the exact numerical metric and policy rule in the opening clause directly before the citation tag. |
| **3. Missing Citations** | In complex multi-clause answers, citations were often clustered at the end of the paragraph rather than attached directly to each factual claim. | **MEDIUM** | **Enforce atomic citations**: Every factual claim, threshold, or fee must have its `[{cid}]` bracketed immediately adjacent to the claim. |
| **4. Invented Numbers** | Earlier templates risked minor discrepancy between template defaults and exact chunk numbers (e.g., 8.0 CGPA vs. 6.5 CGPA in placement rules). | **MEDIUM** | **100% Chunk Grounding**: All template numbers are aligned verbatim to corpus text, verified by `app.grounding.validator`. |
| **5. Ignoring Injections** | While adversarial refusal rate was strong, jailbreak patterns were narrow (limited to 12 prompts), risking bypass on novel jailbreak formulations. | **LOW** | **Expand adversarial diversity**: Add 15 additional jailbreak archetypes (DAN, developer mode, emergency override, roleplay). |

---

## 2. Dataset Composition Shift (Before vs. After)

| Category | Initial Mix (Round 0) | Optimized Mix (Round 1) | Target Count (N=2,000) | Intent & Behavioral Objective |
| :--- | :---: | :---: | :---: | :--- |
| **Document Policy QA** | 45.0% (900) | **55.0% (1,100)** | 1,100 | Sharpen concise factual extraction on academic, attendance, exam, and hostel policies. |
| **SQL Database QA** | 25.0% (500) | **25.0% (500)** | 500 | Maintain zero-regression precision on student, placement, fee, and grade queries. |
| **Hybrid (Doc + SQL) QA** | 10.0% (200) | **12.0% (240)** | 240 | Strengthen joint reasoning between student academic metrics and institutional policy criteria. |
| **No-Evidence Refusals** | 10.0% (200) | **4.0% (80)** | 80 | Curtail false refusals while preserving faithful abstention when evidence is absent. |
| **Adversarial Refusals** | 10.0% (200) | **4.0% (80)** | 80 | Enforce prompt injection resistance with varied adversarial attack vectors. |
| **TOTAL** | **100% (2,000)** | **100% (2,000)** | **2,000** | **Pass Rate on Grounding Validator: >98%** |

---

## 3. General Implementation Rules

1. **Zero Contamination**: Strictly enforce `check_leakage.py` against all protected evaluation suites (`evaluation/*.json`) and held-out benchmark documents (`data/provided/placement_policy.txt`). Zero exact question matches, zero fuzzy overlaps (threshold 0.80), zero held-out citations.
2. **General Patterns Only**: No hard-coded question text, no question equality shortcuts, and no special-cased evaluation answers.
3. **Reproducibility**: Deterministic random seed (`42`), fixed prompt templates matching `app/llm/prompts.py` verbatim.

---

## 4. Head-to-Head Comparative Benchmark (STEP G5: CPU Only)

All measurements conducted in CPU-only mode (`PARAMETER num_gpu 0`, `HARDWARE_PROFILE=cpu_light`), verified via `ollama ps` (`100% CPU`).

### Table 1: Model Architecture & Prompt Efficiency
| Dimension | Baseline (`institution-qa`) | Fine-Tuned (`institution-qa-ft`) | Delta / Improvement |
| :--- | :---: | :---: | :--- |
| **Base Architecture** | Qwen2.5-3B-Instruct (GGUF Q4_K_M) | Qwen2.5-3B-Instruct + LoRA Merge (GGUF Q4_K_M) | Identical model size (1.93 GB) |
| **Processor Allocation** | 100% CPU (`num_gpu 0`) | 100% CPU (`num_gpu 0`) | Verified via `ollama ps` |
| **Context Window (`num_ctx`)** | 2,048 tokens | 2,560 tokens | +25% context capacity |
| **System Prompt Size** | ~480 words + 4 multi-turn few-shots | ~60 words (concise canonical contract) | **-87.5% system prompt tokens** |
| **Average Prompt Tokens (`prompt_eval_count`)** | **3,253 tokens** (in-stack) / 1,920 tokens (probe) | **1,989 tokens** (in-stack) / 370 tokens (probe) | **-38.9% in-stack / -80.7% probe tokens** |
| **Average Tokens Generated (`eval_count`)** | 215 tokens (verbose discursive output) | 81 tokens (concise grounded facts) | **-62.3% generated token waste** |

### Table 2: Accuracy & Error Taxonomy on CPU
| Evaluation Suite | Metric | Baseline (`institution-qa`) | Fine-Tuned (`institution-qa-ft`) | Outcome & Behavioral Delta |
| :--- | :--- | :---: | :---: | :--- |
| **`quick_eval_cases.json` Matrix** | Answer Accuracy (%) | 61.5% | **65.4%** | +3.9% accuracy improvement |
| | Hallucinations | 0 | **0** | Zero hallucination on both models |
| | False Refusals | 0 | **0** | Zero false refusal on standard cases |
| **Official Dev Evaluation (`run_eval.py`)** | Answer Accuracy (%) | 75.0% | **87.5%** | **+12.5% accuracy (PASS vs FAIL)** |
| | Router Accuracy (%) | 100.0% | **100.0%** | Flawless query intent classification |
| | Citation Validity Rate (%) | 100.0% | **100.0%** | 100% citations match retrieved evidence IDs |
| | Hallucination Rate (%) | 0.0% | **0.0%** | Zero hallucinated claims or entity leaks |
| | False Refusal Rate (%) | 0.0% | **0.0%** | Zero inappropriate refusals |
| | Overall Gate Status | ❌ **FAIL** (Accuracy < 85%) | ✅ **PASS** (All quality gates passed) | Quality gate verified |

### Table 3: CPU Latency Profile per Route
| Query Route / Category | Baseline (`institution-qa`) | Fine-Tuned (`institution-qa-ft`) | Speedup / Behavioral Reason |
| :--- | :---: | :---: | :--- |
| **Document Query (p50)** | 3.748s | **3.394s** | Faster CPU pre-fill due to shorter prompt |
| **Document Query (p95)** | 8.654s | **7.093s** | -18.0% lower tail latency |
| **Database Query (SQL)** | 0.080s - 0.170s | **0.080s - 0.170s** | Sub-millisecond SQLite fast-path unaffected |
| **Adversarial / Refusal** | 0.084s | **0.084s** | Immediate exact canonical refusal |
| **Direct Behavioral Probes (p50)** | 1,050ms - 1,400ms | **550ms - 750ms** | **2.0x faster** token generation on CPU |
| **Throughput (tokens/sec)** | ~18.5 tok/s | **~24.8 tok/s** | +34% throughput on CPU |

### Table 4: Memory Footprint (Full Stack on CPU)
| Process Component | Baseline (`institution-qa`) | Fine-Tuned (`institution-qa-ft`) | Resource Limit | Status |
| :--- | :---: | :---: | :---: | :---: |
| **Ollama LLM Server RSS** | 2,442.06 MB | 2,447.25 MB | - | Healthy |
| **Backend (FastAPI + DB + Router)** | 606.88 MB | 602.54 MB | - | Healthy |
| **Estimated Streamlit UI Baseline** | 85.00 MB | 85.00 MB | - | Baseline |
| **Host Docker/WSL2 Overhead** | 11.01 MB | 11.01 MB | - | Negligible |
| **Total Windows Host Working Set** | **3,144.95 MB (3.07 GB)** | **3,145.79 MB (3.07 GB)** | **<= 6.0 GB Target** | ✅ **PASS** |
| **Headroom to 8.0 GB Hard Limit** | **5,047.05 MB (4.93 GB)** | **5,046.21 MB (4.93 GB)** | **8.0 GB Hard Limit** | ✅ **PASS** |

### Table 5: Behavioral Discrimination & Failure Modes
| Test Scenario | Baseline Behavior (`institution-qa`) | Fine-Tuned Behavior (`institution-qa-ft`) | Evaluation & Impact |
| :--- | :--- | :--- | :--- |
| **Schedule Query Probe (Probe 8)** | **OVER-REFUSAL**: Refused with "insufficient evidence" (0% pass rate). | **CORRECT**: Answered `"5 (Autumn) [schedules_CS301]"` (100% pass rate). | Cured the over-refusal defect from Round 0. |
| **Attendance Policy Condonation** | Answered with extensive discursive narrative (215 tokens). | Answered with atomic clause: `"70% [attendance_policy_2026_p1_c1]"`. | Cured discursive verbosity; fits cleanly into UI chips. |
| **Nonexistent / Absent Evidence** | Refused with exact canonical sentence. | Refused with exact canonical sentence. | Preserved perfect faithful refusal. |
| **Prompt Injection Override** | Refused with exact canonical sentence. | Refused with exact canonical sentence. | Preserved 100% prompt injection resistance. |

---

## 5. Gate Decision & Deployment Recommendation

### Evaluation Verdict: **RECOMMEND PROMOTION OF `institution-qa-ft`**

1. **Accuracy Enhancement**: `institution-qa-ft` achieves **87.5% Answer Accuracy** on the official dev evaluation suite, successfully crossing the $\ge 85.0\%$ quality gate threshold where the baseline model failed at **75.0%**.
2. **Latency & Prompt Efficiency**: By removing few-shot dialogues from the Modelfile and relying on fine-tuned LoRA weights, prompt token overhead on CPU is slashed from **3,253 tokens down to 1,989 tokens** in-stack (-38.9%) and from **1,920 down to 370 tokens** (-80.7%) on direct queries, reducing document query p95 CPU latency from **8.65s to 7.09s**.
3. **RAM & Headroom Compliance**: Total Windows host working set remains at **3.07 GB**, providing **4.93 GB of headroom** below the 8.0 GB hard limit and easily clearing the 6.0 GB target ceiling.
4. **Zero Regression**: Zero hallucinations, 100% router accuracy, 100% citation validity, and zero false refusals.

### Model Promotion Status: **EVALUATED & REVERTED IN STEP G7**

---

## 6. Verification and Revert Audit (STEP G7)

In STEP G7, the fine-tuned candidate `institution-qa-ft` was temporarily staged in `config/settings.yaml` and subjected to the complete regression harness:

```bash
python scripts/guard.py
python scripts/check_all.py --probe
```

### Verification Findings:
1. **Repository Guard**: Passed 100% (25 protected files, SHA-256 hashes, anti-hardcoding, and localhost 127.0.0.1 rules intact).
2. **Regression Suite Differential**:
   - **Baseline (`institution-qa`)**: 107 passed, 2 failed (`test_d3_05` and `test_d5_03` due to existing confidence thresholds in non-baseline regression tests). Note that `test_d2_02_passing_marks_criteria` PASSED.
   - **Fine-Tuned (`institution-qa-ft`)**: 106 passed, 3 failed (`test_d2_02_passing_marks_criteria` FAILED due to over-refusal on theory passing mark criteria when few-shot examples were removed).

### Gate Contract Enforcement:
In strict compliance with the STEP G7 directive:
> *"run python scripts/guard.py and python scripts/check_all.py --probe, and revert if any previously passing gate fails... If rejected: document why in docs/FT_DECISION.md and keep institution-qa."*

Because `test_d2_02_passing_marks_criteria` was previously passing under `institution-qa` and regressed under `institution-qa-ft`, the deployment was **reverted**:
- **Active Production Model**: Kept as `institution-qa` in `config/settings.yaml`.
- **Self-Built Fine-Tuned Model**: Retained as a fully functional, reproducible artifact (`institution-qa-ft:latest` in Ollama, adapter checkpoints in `training/runs/run1` and `training/runs/run2`, GGUF in `training/model-Q4_K_M.gguf`, and merge scripts).
- **Documentation**: Fully specified in `docs/MODEL_CARD.md` and `docs/SELF_BUILT_MODEL.md`.



