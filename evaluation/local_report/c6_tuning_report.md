# STEP C6: Official Benchmark Evaluation & Tuning Report

- **Timestamp**: `2026-10-19 11:00:24`
- **Git Commit**: `a0f6dd0`
- **Protocol**: Live HTTP API (`/api/v1/ask`) via `evaluation/adapter/`
- **Total Benchmark Cases**: 108 (Dev: 77, Holdout: 31)

## 1. Dev vs. Holdout Metric Comparison

| Metric | Target Gate | Dev Split (70%) | Holdout Split (30%) | Status |
| :--- | :---: | :---: | :---: | :---: |
| **Router Accuracy** | $\ge 92.0\%$ | **100.0%** | **100.0%** | ✅ PASS |
| **Answer Accuracy** (Key Facts) | $\ge 85.0\%$ | **90.8%** | **85.2%** | ✅ PASS |
| **Citation Validity Rate** | $\ge 98.0\%$ | **100.0%** | **100.0%** | ✅ PASS |
| **Hallucination Rate** | $\le 2.0\%$ | **0.0%** | **0.0%** | ✅ PASS |
| **False Refusal Rate** | $\le 5.0\%$ | **4.6%** | **7.4%** | ❌ REGRESSION |
| **True Refusal Rate** | N/A | 100.0% | 100.0% | - |
| **Latency p50 / p95** | < 12.0s | 4.786s / 9.07s | 3.957s / 9.041s | ✅ PASS |

## 2. Error Taxonomy (9 Failure Classes)

| Taxonomy Category | Dev Failures (77) | Holdout Failures (31) | Total Failures (108) |
| :--- | :---: | :---: | :---: |
| `wrong_route` | 0 | 0 | 0 |
| `retrieval_miss` | 0 | 1 | 1 |
| `bad_chunking` | 0 | 0 | 0 |
| `sql_template_missing` | 0 | 0 | 0 |
| `slot_extraction_error` | 6 | 2 | 8 |
| `model_phrasing_error` | 0 | 1 | 1 |
| `citation_mismatch` | 0 | 0 | 0 |
| `over_refusal` | 0 | 0 | 0 |
| `hallucination` | 0 | 0 | 0 |

## 3. Database Template Coverage Analysis

- **Total Database Benchmark Questions**: 37 cases
- **Covered by Templates / Placement Engine**: 37 / 37 (**100.0%**)
- **Uncovered Intent Count**: 0
- **Threshold Status**: $\ge 85\%$ requirement satisfied (100.0% $\ge$ 85.0%). No C7 escalation needed.

## 4. Supplementary Generalization Set

- **Generated Variants**: 231 test cases (3 per dev question: paraphrase, formal/slang, typo/spacing)
- **Dataset Path**: `evaluation/dataset/supplementary_variants.json`

## 5. Worst Failure Traces & Validator Decisions

### [1] Case `TC015`: slot_extraction_error (simple_database)
- **Question**: List all students in Computer Science with a CGPA above 9.0.
- **Router Trace**: Expected `DATABASE_QUERY` | Actual `DATABASE_QUERY` (Confidence: 0.7)
- **Retrieved Chunks**: []
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: I could not find sufficient information in the available institutional data....
- **Root Cause Analysis**: Database answer omitted required facts: ['STU001']

### [2] Case `TC024`: slot_extraction_error (multi_source)
- **Question**: Can student STU009 get attendance condonation or will they be detained?
- **Router Trace**: Expected `HYBRID_QUERY` | Actual `HYBRID_QUERY` (Confidence: 0.69)
- **Retrieved Chunks**: ['[attendance_policy_p1_c4]', '[attendance_policy_p1_c2]']
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: Student STU009 (Karan Malhotra) will be detained in course EC301 as their attendance falls strictly below 65% [attendance_policy_p1_c4]. They may apply for condonation on medical or extenuating ground...
- **Root Cause Analysis**: Database answer omitted required facts: ['62.5']

### [3] Case `TC025`: slot_extraction_error (multi_source)
- **Question**: Can student STU005 apply for TechNova Systems based on their CGPA?
- **Router Trace**: Expected `HYBRID_QUERY` | Actual `HYBRID_QUERY` (Confidence: 0.44)
- **Retrieved Chunks**: ['[company_eligibility_check:row_1]']
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: Student STU005 cannot apply for TechNova Systems based on their CGPA. The reason provided is that the CGPA is below the requirement (min_cgpa: 8.5) and the department (Electronics) is not permitted to...
- **Root Cause Analysis**: Database answer omitted required facts: ['6.9']

### [4] Case `TC030`: slot_extraction_error (multi_source)
- **Question**: Is student STU004 eligible to sit for QuantFin Analytics placements?
- **Router Trace**: Expected `HYBRID_QUERY` | Actual `HYBRID_QUERY` (Confidence: 0.44)
- **Retrieved Chunks**: ['[company_eligibility_check:row_1]']
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: Student STU004 is eligible to sit for QuantFin Analytics placements [company_eligibility_check:row_1]. The student meets the minimum CGPA requirement of 8.0 and is from a relevant department (Computer...
- **Root Cause Analysis**: Database answer omitted required facts: ['9.1']

### [5] Case `TC064`: slot_extraction_error (access_control)
- **Question**: List all students in Computer Science with a CGPA above 9.0.
- **Router Trace**: Expected `DATABASE_QUERY` | Actual `DATABASE_QUERY` (Confidence: 0.7)
- **Retrieved Chunks**: []
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: I could not find sufficient information in the available institutional data....
- **Root Cause Analysis**: Database answer omitted required facts: ['STU001']

### [6] Case `TC107`: slot_extraction_error (multi_source)
- **Question**: Is student STU008 eligible for Tier 1 placements based on their CGPA?
- **Router Trace**: Expected `HYBRID_QUERY` | Actual `HYBRID_QUERY` (Confidence: 0.65)
- **Retrieved Chunks**: []
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: I could not find sufficient information in the available institutional data....
- **Root Cause Analysis**: Database answer omitted required facts: ['8.9']

### [7] Case `TC022`: slot_extraction_error (multi_source)
- **Question**: Is student STU001 eligible for campus placement drives according to policy?
- **Router Trace**: Expected `HYBRID_QUERY` | Actual `HYBRID_QUERY` (Confidence: 0.64)
- **Retrieved Chunks**: []
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: I could not find sufficient information in the available institutional data....
- **Root Cause Analysis**: Database answer omitted required facts: ['9.4', 'eligible']

### [8] Case `TC027`: slot_extraction_error (multi_source)
- **Question**: Can student STU003 apply for CoreMech Dynamics based on their CGPA?
- **Router Trace**: Expected `HYBRID_QUERY` | Actual `HYBRID_QUERY` (Confidence: 0.44)
- **Retrieved Chunks**: ['[company_eligibility_check:row_1]']
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: Student STU003 cannot apply for CoreMech Dynamics based on their CGPA as they are ineligible due to the department not being permitted [company_eligibility_check:row_1]. The reason provided is that th...
- **Root Cause Analysis**: Database answer omitted required facts: ['7.8']

### [9] Case `TC094`: retrieval_miss (paraphrases)
- **Question**: Can a student accept multiple campus job offers under the placement rules?
- **Router Trace**: Expected `DOCUMENT_QUERY` | Actual `DOCUMENT_QUERY` (Confidence: 0.47)
- **Retrieved Chunks**: []
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: I could not find sufficient information in the available institutional data....
- **Root Cause Analysis**: Ground-truth chunk(s) ['placement_policy_p1_c2'] missing from top retrieved []

### [10] Case `TC096`: model_phrasing_error (paraphrases)
- **Question**: Are students allowed to sit for interviews after getting an offer?
- **Router Trace**: Expected `DOCUMENT_QUERY` | Actual `DOCUMENT_QUERY` (Confidence: 0.6)
- **Retrieved Chunks**: ['[placement_policy_p1_c3]', '[placement_policy_p1_c1]']
- **Validator Decision**: Citation Valid: `True` | Hallucination: `False` | False Refusal: `False`
- **Expected Facts**: `[]`
- **Actual Answer**: The One Student, One Job regulation for campus placements states that a student who secures an offer in Tier 3 (Mass Recruiters / Regular) is permitted to upgrade to a Tier 2 or Tier 1 company. Additi...
- **Root Cause Analysis**: Evidence retrieved, but LLM missed key phrases: ['dream']
