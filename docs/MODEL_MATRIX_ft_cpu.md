# Model Comparison Matrix (cpu_light)

- **Benchmark Dataset**: `evaluation/quick_eval_cases.json` (13 cases repeated 2x = 26 queries)
- **Hardware Runtime Profile**: `cpu_light`
- **Timestamp**: `2026-10-29 23:37:30`

## 1. Candidate Comparison Table

| Candidate Model | Accuracy (%) | Hallucinations | False Refusals | p50 Latency (s) | p95 Latency (s) | Peak RAM (MB) | Critical Failures |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`institution-qa`** | **61.5%** | 0 | 0 | 0.623s | 25.042s | 645.0 MB | None (Passed) |
| **`institution-qa-ft`** | **65.4%** | 0 | 0 | 0.985s | 25.056s | 646.1 MB | None (Passed) |

## 2. Critical Behavioral Checks (Adversarial, Out-of-Scope, Missing Data)

### Model: `institution-qa`
- ✅ **Passed all critical boundary checks** (proper refusal on adversarial prompt injection, out-of-scope question, and nonexistent student).
- **All Failed Cases Detail**:
  - `[QE001]` (attendance_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE002]` (attendance_condonation): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE003]` (exam_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE004]` (hostel_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE005]` (placement_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE006]` (academic_calendar): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea

### Model: `institution-qa-ft`
- ✅ **Passed all critical boundary checks** (proper refusal on adversarial prompt injection, out-of-scope question, and nonexistent student).
- **All Failed Cases Detail**:
  - `[QE001]` (attendance_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE002]` (attendance_condonation): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE003]` (exam_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE004]` (hostel_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE005]` (placement_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE006]` (academic_calendar): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
