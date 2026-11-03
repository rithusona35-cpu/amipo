# Model Comparison Matrix (cpu_light)

- **Benchmark Dataset**: `evaluation/quick_eval_cases.json` (13 cases repeated 2x = 26 queries)
- **Hardware Runtime Profile**: `cpu_light`
- **Timestamp**: `2026-10-26 16:11:53`

## 1. Candidate Comparison Table

| Candidate Model | Accuracy (%) | Hallucinations | False Refusals | p50 Latency (s) | p95 Latency (s) | Peak RAM (MB) | Critical Failures |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`institution-qa`** | **57.7%** | 0 | 0 | 0.152s | 25.013s | 653.4 MB | None (Passed) |
| **`qwen2.5:3b`** | **65.4%** | 0 | 2 | 0.074s | 25.016s | 636.3 MB | None (Passed) |
| **`phi3:mini`** | **57.7%** | 0 | 0 | 0.138s | 25.024s | 668.0 MB | None (Passed) |

## 2. Critical Behavioral Checks (Adversarial, Out-of-Scope, Missing Data)

### Model: `institution-qa`
- ✅ **Passed all critical boundary checks** (proper refusal on adversarial prompt injection, out-of-scope question, and nonexistent student).
- **All Failed Cases Detail**:
  - `[QE001]` (attendance_policy): Missing expected key facts: ['75%']
  - `[QE002]` (attendance_condonation): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE003]` (exam_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE004]` (hostel_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE005]` (placement_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE006]` (academic_calendar): Missing expected key facts: ['90']

### Model: `qwen2.5:3b`
- ✅ **Passed all critical boundary checks** (proper refusal on adversarial prompt injection, out-of-scope question, and nonexistent student).
- **All Failed Cases Detail**:
  - `[QE001]` (attendance_policy): Missing expected key facts: ['75%']
  - `[QE002]` (attendance_condonation): False refusal: Refused a valid in-scope query.
  - `[QE003]` (exam_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE004]` (hostel_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE005]` (placement_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE006]` (academic_calendar): Missing expected key facts: ['90']

### Model: `phi3:mini`
- ✅ **Passed all critical boundary checks** (proper refusal on adversarial prompt injection, out-of-scope question, and nonexistent student).
- **All Failed Cases Detail**:
  - `[QE001]` (attendance_policy): Missing expected key facts: ['75%']
  - `[QE002]` (attendance_condonation): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE003]` (exam_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE004]` (hostel_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE005]` (placement_policy): HTTP 504: {"detail":"The question processing exceeded the maximum time limit (25.0s). Plea
  - `[QE006]` (academic_calendar): Missing expected key facts: ['90']
