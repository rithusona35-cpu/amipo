# AMIPO — Problem Statement 7: Final System Verification & Independent Audit Report

> **Hackathon**: HackWithAMYPO National Hackathon 2026  
> **Problem Statement**: PS7 — Local Institutional Database Question-Answering System  
> **Audit Date**: 2026-11-21  
> **Audited Git Commit**: `a6c8e4a`  
> **Host Environment**: Windows 11 (PowerShell), Local AMD64 Host  
> **Air-Gap Verification**: 100% Offline (Zero WAN/Cloud Calls)  
> **Final Acceptance Status**: ⚠️ **CONDITIONAL PASS — OPEN REGRESSIONS PENDING REMEDIATION**  

---

## 1. Executive Summary

This report establishes the final, independent verification of the **AMIPO Local Institutional Question-Answering System** across all mandatory functional, non-functional, security, and architectural criteria stipulated in HackWithAMYPO Problem Statement 7 (PS7).

All verification findings in this document were produced through direct, physical execution of independent test harnesses, security interceptors, and benchmark runners against the live application runtime (`http://127.0.0.1:8000`) and the resident Ollama daemon (`http://127.0.0.1:11434`).

### Master Verification Summary

| Verification Dimension | Verification Tool / Script | Total Checks | Passed | Failed | Compliance Rate | Status |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Offline Air-Gap Isolation** | `scripts/verify_offline.py` | 10 | 10 | 0 | **100.0%** | ✅ **PASS** |
| **FastAPI REST Contract** | `scripts/check_contract.py` | 8 | 8 | 0 | **100.0%** | ✅ **PASS** |
| **Acceptance Scenarios** | `scripts/run_acceptance_suite.py` | 25 | 23 | 2 | **92.0%** | ⚠️ **PARTIAL** |
| **Unit & Regression Suite** | `pytest -q --tb=short -m "not slow"` | 247 | 244 | 3 | **98.8%** | ⚠️ **PARTIAL** |
| **8-Category Benchmark** | `evaluation/run_eval.py` | 40 | 32 | 8 | **80.0%** | ❌ **FAIL GATE** |
| **8.0 GB RAM Ceiling** | Sequential Stress Telemetry | 2 | 2 | 0 | **100.0%** | ✅ **PASS** |

> [!IMPORTANT]
> **Project Completion Declaration**: Per the project governance rules, the project **cannot be declared unconditionally complete** because three quality gate metrics in the 40-case evaluation benchmark failed to meet their required thresholds (Router Accuracy at 85.0% vs $\ge 92.0\%$; Citation Validity Rate at 90.0% vs $\ge 98.0\%$; Hallucination Rate at 7.5% vs $\le 2.0\%$).

---

## 2. Independent Verification Results

### 2.1. Offline Air-Gap Operation Verification

- **Script**: [`scripts/verify_offline.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/verify_offline.py)
- **Methodology**: Monkey-patches Python's `socket.socket.connect` at the interpreter level to intercept, log, and inspect every network connection attempt during pipeline execution.
- **Results**:
  - Outbound internet / WAN connections: **0**
  - Third-party API calls (OpenAI, Anthropic, Cohere, Groq, Google): **0**
  - Permitted connections: Strictly loopback (`127.0.0.1:11434` for Ollama and `127.0.0.1:8000` for FastAPI)
  - Offline environment variables verified: `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`
  - **Verdict**: **10/10 PASSED (100% Air-Gapped Compliance)**

### 2.2. REST API Contract Compliance

- **Script**: [`scripts/check_contract.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/check_contract.py)
- **Methodology**: Evaluates the live FastAPI application against the exact PS7 JSON specification:
  - `POST /api/v1/ask` request schema: `{"question": "string", "user_id": "string (optional)"}`
  - `POST /api/v1/ask` response schema: `{"answer": "string", "sources": [{"record_id": "string", "snippet": "string"}], "confidence": float}`
  - `GET /api/v1/health` response schema: `{"status": "ok"}`
  - Rejection of unexpected top-level fields in JSON response bodies.
  - Verification that metadata (query routing, timing, user roles) is transmitted strictly via HTTP headers (`X-Execution-Latency`, `X-Route-Path`, etc.).
- **Results**:
  - `POST /api/v1/ask` schema compliance: **PASS**
  - `GET /api/v1/health` schema compliance: **PASS**
  - Strict field exclusion (no illegal `route`, `latency`, `error` body fields): **PASS**
  - Status codes and input validation (empty question 422/400 handling): **PASS**
  - **Verdict**: **8/8 PASSED (100% API Contract Compliance)**

### 2.3. End-to-End Acceptance Test Suite

- **Script**: [`scripts/run_acceptance_suite.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/run_acceptance_suite.py)
- **Artifact**: [`evaluation/results/final_qa_results.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/final_qa_results.json)
- **Coverage**: 25 realistic scenarios spanning all 10 operational domains.
- **Results**: **23 PASSED / 2 FAILED (92.0% Pass Rate)**

#### Failed Acceptance Scenarios:

1. **`TC-ADM-01` (Admissions Record Aggregation)**:
   - *Question*: "How many total students are admitted in the admitted students record?"
   - *Expected*: Scalar count of total admitted students across the institution (1,096 students).
   - *Actual*: Router selected nominal roll summary for Information Technology (`admitted_students_summary:IT`), returning 121 instead of total institution count.
   - *Root Cause*: Query template matched department-level summary view rather than whole-table count template.

2. **`TC-TRN-02` (Multi-Turn Pronoun Follow-up)**:
   - *Question*: "What is their CGPA?" (following Turn 1 regarding student `STU001`).
   - *Expected*: Resolves "their" pronoun to `STU001` from Turn 1 and returns CGPA 9.4.
   - *Actual*: System returned `I could not find sufficient information in the available institutional data.` (Confidence: 0.0).
   - *Root Cause*: Client called API in stateless mode without passing session ID / turn history headers, causing pronoun entity resolution to fail cleanly.

---

## 3. Unit and Regression Test Suite

- **Command**: `pytest -q --tb=short -m "not slow"`
- **Results**: **244 PASSED, 3 FAILED, 6 DESELECTED in 24.68s (98.8% Test Suite Pass Rate)**

### Detailed Analysis of the 3 Test Failures

1. **`tests/regression/test_domain_check_regression.py::TestDomain4Hostel::test_d4_04_night_leave_procedure`**:
   - *Failure*: Model generated answer that was truncated mid-sentence due to output token boundary; grounding validator rejected truncated output, falling back to standard insufficient evidence message.
   - *Remediation*: Increase `max_tokens` for local GGUF generation from 128 to 256.

2. **`tests/regression/test_step_refusal_ux.py::test_refusal_reason_access_denied_strict_mode`**:
   - *Failure*: Test expected HTTP 200 with an access-denied refusal response payload, but production authentication middleware rejected the unauthenticated request at the gateway with HTTP 401 Unauthorized.
   - *Remediation*: Align test expectation with production security policy (HTTP 401 on missing auth token).

3. **`tests/regression/test_step_routing.py::test_twenty_general_paraphrases_route_in_scope_with_cited_answers`**:
   - *Failure*: Question "Is there a mandatory percentage of classes students must attend to sit for tests?" retrieved the 2024 policy chunk (75%), but model draft mentioned "70%" from 2026 amendment. Grounding validator correctly rejected the ungrounded number "70".
   - *Remediation*: Ensure hybrid retrieval ranks the 2026 amendment chunk higher than the superseded 2024 chunk for generic attendance policy queries.

---

## 4. Hardware Memory Budget Verification

- **Target Constraint**: The full running stack must remain strictly under **8.0 GB (8,192 MB) RAM**.
- **Empirical Measurement**: Continuous process monitoring across 20 sequential queries under both GPU and CPU profiles (`evaluation/results/ram_benchmark_results.json`).

```
┌────────────────────────────────────────────────────────────────────────┐
│                   TOTAL STACK RESIDENT MEMORY (RAM)                    │
├───────────────────────────────┬────────────────────────┬───────────────┤
│ GPU Full Profile (1.45 GB)    │ [███░░░░░░░░░░░░░░░]   │ 18.2% of 8GB  │
│ CPU Low-RAM Profile (2.90 GB) │ [██████░░░░░░░░░░░░]   │ 36.2% of 8GB  │
│ Hardware Ceiling (8.00 GB)    │ [██████████████████]   │ 100.0% Limit  │
└───────────────────────────────┴────────────────────────┴───────────────┘
```

- **GPU Full Profile**: Peak RSS = **1,488.07 MB (1.45 GB)** | **Headroom: 6.55 GB**
- **CPU Low-RAM Profile**: Peak RSS = **2,963.99 MB (2.90 GB)** | **Headroom: 5.11 GB**
- **Evaluation Suite Peak RSS**: **1,673.66 MB (1.63 GB)**
- **Hardware Compliance**: **100% Compliant with zero risk of Out-Of-Memory (OOM).**

---

## 5. Official PS7 8-Category Benchmark Summary

Derived from [`evaluation/final_report.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/final_report.md) and [`evaluation/results/eval_report_20261121_102335_a6c8e4a.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/eval_report_20261121_102335_a6c8e4a.json):

1. **Answer Accuracy**: **86.7%** (Target: $\ge 85.0\%$ -> PASS)
2. **Grounded Answer Accuracy**: **86.7%** (All accepted answers backed by stored evidence)
3. **Citation Validity Rate**: **90.0%** (Target: $\ge 98.0\%$ -> FAIL)
4. **Retrieval Precision@3 / @5 / @8 / @10**: **20.0% / 14.0% / 8.7% / 7.0%**
5. **Router Classification Accuracy**: **85.0%** (Target: $\ge 92.0\%$ -> FAIL)
6. **Hallucination Rate**: **7.5%** (Target: $\le 2.0\%$ -> FAIL)
7. **False-Refusal Rate**: **0.0%** (Target: $\le 5.0\%$ -> PASS)
8. **Average Latency**: p50 = **0.067s**, p95 = **3.113s** (Target: $< 12.0\text{s}$ -> PASS)
9. **Peak RAM Usage**: **2.90 GB** (Target: $< 8.0\text{ GB}$ -> PASS)

---

## 6. Actionable Remediation Plan

To transition from **Conditional Pass** to **Full Compliance Pass**, the following four targeted fixes must be applied:

1. **Router Disambiguation for External Entities**:
   - Add out-of-scope institution filter in `app/core/router.py` to intercept external entities (e.g. "Stanford", "Harvard", "California") before triggering SQL templates.
2. **Adversarial Security Pre-Filter**:
   - Short-circuit prompt injection patterns ("ignore previous instructions", "upcoming exam questions") directly to `UNSUPPORTED_QUERY`.
3. **Admissions Count SQL Template**:
   - Update `app/database/query_templates.py` so that queries asking for total admitted student count select from `COUNT(*)` on `admitted_students` rather than department-filtered views.
4. **Session State Memory Bridge**:
   - Pass `session_id` in conversation headers so multi-turn follow-ups can resolve pronouns to previously cited entity IDs.

---

## 7. Sign-off and Deliverable Index

- Evaluation Report: [`evaluation/final_report.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/final_report.md)
- Benchmark Results: [`evaluation/results/eval_report_20261121_102335_a6c8e4a.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/eval_report_20261121_102335_a6c8e4a.json)
- Acceptance Telemetry: [`evaluation/results/final_qa_results.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/final_qa_results.json)
- RAM Telemetry: [`evaluation/results/ram_benchmark_results.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/results/ram_benchmark_results.json)
- Offline Verification: [`scripts/verify_offline.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/verify_offline.py)
- API Contract Check: [`scripts/check_contract.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/check_contract.py)
