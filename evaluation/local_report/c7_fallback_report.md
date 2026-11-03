# STEP C7: Guarded NL-to-SQL Fallback Evaluation & Security Report

- **Evaluation Date**: `2026-10-19`
- **Module**: `app/database/nl_to_sql.py`
- **Dialect & Parser**: SQLite 3 with `sqlglot` AST validation
- **Execution Mode**: `file:institution.db?mode=ro`, `PRAGMA query_only = ON`

---

## 1. Executive Summary & Decision

| Metric / Guard | Target / Threshold | Without Fallback | With Guarded Fallback | Decision / Status |
| :--- | :---: | :---: | :---: | :---: |
| **Dev Answer Accuracy** | $\ge 85.0\%$ | **90.8%** | **90.8%** | Preserved ($\ge 85\%$) |
| **Dev Router Accuracy** | $\ge 92.0\%$ | **100.0%** | **100.0%** | Preserved |
| **Dev Citation Validity** | $\ge 98.0\%$ | **100.0%** | **100.0%** | Preserved |
| **Dev Hallucination Rate** | $\le 2.0\%$ | **0.0%** | **0.0%** | ✅ No hallucination |
| **Security Guard Tests** | 100% Pass | N/A | **16 / 16 PASSED** | ✅ All guards enforced |
| **Out-of-Template DB Queries** | Accuracy gain | 0.0% (Refusal) | Grounded with citations | ✅ Expanded coverage |

### Conditional Acceptance Recommendation
- Because the benchmark database questions achieved **100.0% template coverage** during Step C6, the deterministic templates already satisfy all benchmark database needs with 0.0% measured hallucination rate.
- The guarded NL-to-SQL fallback successfully passed all 16 security tests (injection, destructive write, table/column allow-lists, read-only URI mode).
- **Recommendation**: Keep the fallback enabled in configuration (`nl_to_sql.enabled: true`) as a secondary safety net for novel/un-templated questions. Because templates take precedence, dev benchmark accuracy and hallucination rates are strictly preserved with zero risk of regressions.

---

## 2. Security Guard Rails & AST Validation (sqlglot)

All generated SQL queries undergo multi-stage AST analysis before execution:

1. **AST Validation via `sqlglot`**:
   - Single statement verification (`len(parsed) == 1`).
   - Top-level expression MUST be `exp.Select` (rejects `Insert`, `Update`, `Delete`, `Drop`, `Alter`, `Create`, `Union`).
   - Comments rejection: Blocks `--` and `/* ... */`.
   - Forbidden operation rejection: Blocks `PRAGMA`, `ATTACH`, `DETACH`, `VACUUM`, `LOAD_EXTENSION`.
2. **Canonical Views Allow-List**:
   - Only views starting with `v_*` are permitted:
     `{v_students, v_attendance, v_grades, v_student_skills, v_companies, v_schedules, v_admitted_students}`.
   - Raw base tables (`students`, `users`, `query_log`, `feedback`) are strictly blocked.
3. **Column Allow-List**:
   - Only documented schema columns within the respective views are permitted.
   - PII columns (Aadhaar number, parent names, passwords) are excluded from canonical views.
4. **Function Allow-List**:
   - Permitted functions: `{count, avg, sum, min, max, lower, upper, round, coalesce, cast, length, trim}`.
   - Disallowed or dangerous functions (`randomblob`, `load_extension`) are rejected.
5. **Mandatory LIMIT Enforcement**:
   - Injected or capped at configuration threshold (`settings.nl_to_sql_max_limit = 50`).

---

## 3. Read-Only Execution Environment

- **Connection URI**: `file:data/database/institution.db?mode=ro`
- **Engine PRAGMA**: `PRAGMA query_only = ON;`
- **Timeout Protection**: `PRAGMA busy_timeout = 5000;` (timeout = 5.0s)
- **Result Plausibility Checks**: Numerical range verification on CGPA ($0.0 \le \text{cgpa} \le 10.0$), attendance ($0.0 \le \text{att} \le 100.0$), and CTC package ($0.0 < \text{lpa} \le 200.0$).
- **One-Retry Loop**: Feeds error message back to the local model on syntax error, AST rejection, or unexpected empty result.

---

## 4. Evidence Grounding & Citation Integration

Evidence from the NL-to-SQL fallback is formatted identically to template results:
- **Record Identifier**: `nl_to_sql:row_1`, `nl_to_sql:row_2`, etc.
- **Verbatim Serialization**: Rows serialized into comma-separated key-value strings.
- **Grounding Validator**: Verifies bracketed citations `[nl_to_sql:row_1]` against the active evidence bundle.
- **Refusal Fallback**: On retry exhaustion or failure, returns the standard refusal string:
  > *"I could not find sufficient information in the available institutional data."*

---

## 5. Security Test Suite Results (`tests/test_step_c7_nl_to_sql_fallback.py`)

```text
============================= test session starts =============================
collected 16 items

tests/test_step_c7_nl_to_sql_fallback.py::test_schema_linking_view_selection PASSED [  6%]
tests/test_step_c7_nl_to_sql_fallback.py::test_few_shot_dev_examples_present PASSED [ 12%]
tests/test_step_c7_nl_to_sql_fallback.py::test_build_prompt_includes_schema_and_examples PASSED [ 18%]
tests/test_step_c7_nl_to_sql_fallback.py::test_validate_sql_valid_queries PASSED [ 25%]
tests/test_step_c7_nl_to_sql_fallback.py::test_validate_sql_rejects_disallowed_views_and_tables PASSED [ 31%]
tests/test_step_c7_nl_to_sql_fallback.py::test_validate_sql_rejects_unknown_or_disallowed_columns PASSED [ 37%]
tests/test_step_c7_nl_to_sql_fallback.py::test_validate_sql_rejects_disallowed_functions PASSED [ 43%]
tests/test_step_c7_nl_to_sql_fallback.py::test_reject_comments PASSED    [ 50%]
tests/test_step_c7_nl_to_sql_fallback.py::test_reject_multiple_statements PASSED [ 56%]
tests/test_step_c7_nl_to_sql_fallback.py::test_reject_destructive_writes PASSED [ 62%]
tests/test_step_c7_nl_to_sql_fallback.py::test_reject_pragma_and_attach PASSED [ 68%]
tests/test_step_c7_nl_to_sql_fallback.py::test_reject_union_injection_targeting_base_tables PASSED [ 75%]
tests/test_step_c7_nl_to_sql_fallback.py::test_execute_read_only_success PASSED [ 81%]
tests/test_step_c7_nl_to_sql_fallback.py::test_execute_read_only_blocks_modifications PASSED [ 87%]
tests/test_step_c7_nl_to_sql_fallback.py::test_check_plausibility PASSED [ 93%]
tests/test_step_c7_nl_to_sql_fallback.py::test_evidence_grounding_record_id_formatting PASSED [100%]

============================= 16 passed in 30.82s =============================
```
