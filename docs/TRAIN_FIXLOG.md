# Fine-Tuning Fix & Diagnostics Log (STEP T8)

> **Execution Branch**: `autopilot/train-2026-10-30`  
> **Supervisor**: Training Doctor Harness (`training/train_with_doctor.py`)  
> **Diagnostics Taxonomy**: T1 (Unknown), T2 (Memory/OOM), T3 (Loss), T4 (GPU/Power), T5 (Environment), T6 (Export), T7 (Behavior/Data)

---

## Change & Fix Register

| Fix ID | Timestamp | Stage | Error / Symptom | Root Cause | Change Applied | Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FIX-T7-01** | 2026-10-30T12:35:00+05:30 | Dataset / Template Alignment | Model emitted only bracketed citation `[record_id]` on behavioral probes | System prompt and prompt template mismatch between `train.jsonl` (3000 chars) and `Modelfile.ft` (250 chars) | Updated `training/build_dataset.py` to consume `training/system_prompt.txt` and `training/prompt_template.txt` verbatim | Regenerated 2,000 examples with 100% template agreement |
| **FIX-T7-02** | 2026-10-30T12:31:00+05:30 | Query Spec / Orchestrator | `test_d5_03` and `test_d3_05` regression failures | Word "classes" triggered `dimension_not_available` aggregate; alias resolution triggered 0.70 confidence cap | Required grouping intent in `app/core/query_spec.py` and confined cap to `is_assumed_interpretation` in `app/core/orchestrator.py` | 100% of regression tests pass (109/109) |

---

