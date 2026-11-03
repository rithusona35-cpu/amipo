# Root Cause Analysis and Trace: Strength Query Defects (STEP TRACE & STEP VERIFY)

## Executive Summary
This document records the exact trace, reproduction, and root cause analysis for the five confirmed defects observed in institutional strength queries (exemplified by the screenshot query `"what is the least class stength"`).

---

## 1. Reproduction of the Screenshot Query
- **Question**: `"what is the least class stength"`
- **Observed Behavior (Before)**:
  - Route: `DATABASE_QUERY`
  - Answer: *"The total student strength in the institutional records is 1112 students (including 16 active senior student records and 1096 first-year nominal roll admissions) [student_count:row_1]"*
  - Sources: Single citation `student_count:row_1` with snippet *"Student strength count: 16"*
  - Confidence: `0.98` (98%)
  - UI Badge: "Verified Sources"

---

## 2. Root Cause Analysis of the Five Confirmed Defects

### Defect 1: Wrong Measure (Measure Substitution)
- **Defect**: The question explicitly asked for `"least"` (minimum), but the system returned total headcount.
- **Root Cause**: The word `"least"` was lost during query routing. In the legacy pipeline, `clean_q` containing `"strength"` matched a greedy count pattern before checking for aggregate modifiers (`min`, `max`, `avg`).
- **Preventing Test**:
  - `tests/test_step_aggregates.py::test_dimension_unsupported_not_substituted`
  - `tests/regression/test_screenshot_scenario.py::test_screenshot_query_dimension_unavailable_and_capped`

### Defect 2: Unsupported Dimension Silent Substitution
- **Defect**: The query asked about `"class"`, a dimension not recorded in the SQLite schema (which only tracks `department`, `sec`, and `semester`/`year`). The legacy system silently substituted total institutional strength instead of declining or informing the user of dimension unavailability.
- **Root Cause**: Absence of schema dimension validation in `QuerySpec`.
- **Preventing Test**:
  - `tests/test_step_aggregates.py::test_dimension_unsupported_not_substituted`
  - `tests/regression/test_screenshot_scenario.py::test_screenshot_query_dimension_unavailable_and_capped`

### Defect 3: Ungrounded Numbers Cited
- **Defect**: The answer text asserted 1112 and 1096 students, but cited only `student_count:row_1` whose snippet only contained 16.
- **Root Cause**: Composite synthesis in template composer without corresponding citation grounding.
- **Preventing Test**:
  - `tests/test_step_alignment.py::test_screenshot_case_unsupported_numbers_blocked`
  - `tests/regression/test_screenshot_scenario.py::test_screenshot_query_dimension_unavailable_and_capped`

### Defect 4: Summed Populations / Spec Alignment Failure
- **Defect**: Summing distinct populations (16 senior students in `students` table + 1096 admissions in `admitted_students` table) without explicit query alignment or aggregate citation records.
- **Root Cause**: Hardcoded fallback template merging two disparate database tables without emitting structured aggregate citations (`v_students:total_count` and `v_admitted_students:total_count`).
- **Preventing Test**:
  - `tests/test_step_alignment.py::test_bare_count_without_aggregate_record_blocked`
  - `tests/test_step_aggregates.py::test_total_strength_explicit_spec`

### Defect 5: Unwarranted 0.98 Confidence & Verified Badge
- **Defect**: Returning 98% confidence and triggering the green "Verified Sources" badge when the answer answered an entirely different question from the evidence.
- **Root Cause**: Deterministic composer fast-path hardcoded `confidence=0.98` rather than evaluating intent match, numeric support coverage, and dimension availability caps.
- **Preventing Test**:
  - `tests/test_step_confidence.py::test_screenshot_case_capped_confidence`
  - `tests/regression/test_screenshot_scenario.py::test_screenshot_query_dimension_unavailable_and_capped` (asserts `confidence <= 0.50`)

---

## 3. Defect-to-Test Prevention Matrix

| Defect ID | Description | Root Cause | Preventing Test | File Location |
|---|---|---|---|---|
| **D1** | Wrong Measure (least $\to$ total) | Missing modifier parsing in QuerySpec | `test_dimension_unsupported_not_substituted` | `tests/test_step_aggregates.py` |
| **D2** | Dimension Silent Substitution | Schema dimension validation absent | `test_screenshot_query_dimension_unavailable_and_capped` | `tests/regression/test_screenshot_scenario.py` |
| **D3** | Ungrounded Numbers Cited | 1112/1096 numbers uncited in snippet | `test_screenshot_case_unsupported_numbers_blocked` | `tests/test_step_alignment.py` |
| **D4** | Spec Alignment Failure | Merging cohorts without spec validation | `test_bare_count_without_aggregate_record_blocked` | `tests/test_step_alignment.py` |
| **D5** | Unwarranted 0.98 Confidence | Hardcoded 0.98 in fast path | `test_screenshot_case_capped_confidence` | `tests/test_step_confidence.py` |

---

## 4. Verification Traces on Comparison Queries

1. `"which department has the highest strength"`:
   - Route: `DATABASE_QUERY`
   - Template: `max_group`
   - Result: Computer Science (7 students) [`v_students:department_max`]
   - Confidence: `1.00` (100% supported, valid dimension)
2. `"average class strength"`:
   - Route: `DATABASE_QUERY`
   - Template: `dimension_not_available`
   - Result: Informs user that `class` dimension is unavailable; suggests department/section breakdown
   - Confidence: `0.50` (capped at 0.50)
3. `"number of students per department"`:
   - Route: `DATABASE_QUERY`
   - Template: `count_by_group`
   - Result: Full department breakdown (Computer Science: 7, Electronics: 4, Information Technology: 3, Mechanical: 2)
   - Confidence: `1.00`
4. `"what is the total strength"`:
   - Route: `DATABASE_QUERY`
   - Template: `count_total`
   - Result: 1112 institutional students (16 senior students [`v_students:total_count`], 1096 admitted [`v_admitted_students:total_count`])
   - Confidence: `1.00` (all numbers cited and supported)
5. `"what is the least class stength"` (Screenshot Query):
   - Route: `DATABASE_QUERY`
   - Template: `dimension_not_available`
   - Result: Explains `class` dimension is not recorded; reports minimum department strength (Mechanical: 2 students) and section counts
   - Confidence: `0.50` (capped at 0.50)
