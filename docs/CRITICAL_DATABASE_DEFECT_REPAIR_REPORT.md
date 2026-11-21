# AMIPO — Critical Database Intelligence Defect Repair Report

**Date**: 2026-11-06  
**Status**: Verified & Completely Resolved (7/7 Defects Repaired)  
**Test Suite**: `tests/test_database_defect_repairs.py` (100% Pass Rate: 7/7 passed in 3.10s)  
**Oracle Suite**: `tests/test_shapes_pandas_oracle.py` (100% Pass Rate: 109/109 passed in 5.63s)  
**Audited Commit**: `3bd933d`  

---

## Executive Summary

During capability auditing of AMIPO against Problem Statement 7 (PS7) for the HackWithAMYPO National Hackathon 2026, seven critical database intelligence defects were identified in natural language SQL routing, slot extraction, SQL templating, and response composition. 

These defects compromised accuracy on fundamental academic queries (e.g., student attendance thresholds, overall student counts, recruitment CGPA criteria, multi-condition queries, and unknown entity resolution).

Following a systematic root-cause analysis, all seven defects were diagnosed, repaired at the architectural root cause, and validated using rigorous automated test suites. Zero fallthrough or regressions were introduced, and 100% pandas oracle equivalence was maintained across all relational shape transformations.

---

## Summary of Defects & Validation Status

| Defect ID | Query Description | Root Cause | Repair Strategy | Empirical Status |
|:---|:---|:---|:---|:---|
| **Defect A** | "List students whose attendance is below 75%." | Inclusive `>=` operator used instead of strict `<`; course-level records returned instead of deduplicated unique students. | Strict `<` operator validation in `query_spec.py`; added `deduplicate_students=True` grouping by student with aggregated course shortages in `query_templates.py`. | **VERIFIED PASSED** |
| **Defect B** | "How many students are currently in the database?" | "database" token incorrectly extracted as a department name; returned 0 matching students. | Added `"database"`, `"databases"`, `"system"`, `"table"`, `"schema"` to `BANNED_ENTITY_WORDS` in `entities.py`; returned authoritative student count (16 senior, 1096 admitted). | **VERIFIED PASSED** |
| **Defect C** | "What is the minimum CGPA required by each company?" | Router mapped question to student minimum CGPA aggregate (returning 6.4) rather than company recruitment requirements. | Implemented `query_company_cgpa_requirements` querying canonical `companies` view ordered by `min_cgpa ASC`; composer formats all company criteria. | **VERIFIED PASSED** |
| **Defect D** | "Find students whose CGPA is above 8.5." | Comparison operator parsing in `query_spec.py` coerced operators to default `>=`; included boundary and lower values. | Strictly differentiated `<`, `<=`, `>`, `>=` in `query_spec.py` and `router.py`; filtered strictly for `cgpa > 8.5`. | **VERIFIED PASSED** |
| **Defect E** | "Which students have a CGPA greater than 8.0 and attendance above 80%?" | Router only processed a single slot; lacked template for multi-condition relational filtering. | Implemented `query_students_by_multi_criteria` joining `students` and `attendance` with `HAVING AVG(attendance_percentage) > ?` and `WHERE cgpa > ?`. | **VERIFIED PASSED** |
| **Defect F** | "What subjects and attendance does student 101 have?" | Numeric student notation (`student 101`) lacked normalization; `ResolutionStatus.NOT_FOUND` fell through to generic refusal or ungrounded responses. | Added `STUDENT_NUM_PATTERN` normalization (`student 101` $\rightarrow$ `STU101`); intercepted `NOT_FOUND` in router and orchestrator to return clean not-found response with database citation. | **VERIFIED PASSED** |
| **Defect G** | "Which students are eligible for a company requiring an 8.0 CGPA?" | Participle `"requiring"` captured as company name; conversational pre-processor intercepted inquiry; lacked generic academic eligibility template. | Excluded participles (`requiring`, `offering`) from company extraction; excluded criterion-specified queries from clarification pre-processor; added `query_students_by_cgpa_criterion` with disclosure note. | **VERIFIED PASSED** |

---

## Detailed Root Cause Analysis & Code Repairs

### Defect A: Attendance Below 75% (Operator & Deduplication)
- **Problem**: Querying for students with attendance below 75% included records with exactly 75.0% attendance, and student `STU005` appeared multiple times because attendance records were stored per-course.
- **Root Cause**: 
  1. Operator parsing defaulted to `>=` when processing percentage comparisons.
  2. SQL query selected rows directly from `attendance` without grouping by `student_id`.
- **Repair**:
  - In `app/core/query_spec.py`: Fixed operator extraction to strictly identify `<` vs `<=`.
  - In `app/database/query_templates.py`: Added `deduplicate_students: bool = False` parameter to `query_students_by_attendance_threshold`. When `True`, executes:
    ```sql
    SELECT 
        s.student_id, 
        s.name, 
        s.department, 
        ROUND(AVG(a.attendance_percentage), 1) as avg_attendance,
        MIN(a.attendance_percentage) as min_attendance_percentage,
        GROUP_CONCAT(a.course_code || ' (' || a.attendance_percentage || '%)', ', ') as courses_below_threshold
    FROM students s
    JOIN attendance a ON s.student_id = a.student_id
    WHERE a.attendance_percentage < ?
    GROUP BY s.student_id, s.name, s.department
    ORDER BY min_attendance_percentage ASC;
    ```
  - In `app/core/composer.py`: Formatted deduplicated student list showing exact course shortages and percentage values.
- **Empirical Evidence**:
  - `test_defect_a_attendance_below_75_operator_and_deduplication` in `tests/test_database_defect_repairs.py` **PASSED**.
  - Returned 3 unique students: `STU009` (min 60.0%), `STU005` (min 65.0%), `STU015` (min 65.0%).
  - Zero duplicate student entries; zero entries with $\ge 75.0\%$.

---

### Defect B: Total Students in the Database
- **Problem**: Querying "How many students are currently in the database?" returned "0 students found in the Database department".
- **Root Cause**: The word `"database"` was matched by the entity resolver as an unrecognized department name, injecting `department = 'database'` into query slots.
- **Repair**:
  - In `app/core/entities.py`: Added `"database"`, `"databases"`, `"system"`, `"systems"`, `"table"`, `"tables"`, `"schema"`, `"schemas"` to `BANNED_ENTITY_WORDS`.
  - In `app/core/router.py`: Added exclusion of database structural terms from department extraction.
  - In `app/database/query_templates.py` (`count_total`): Provided authoritative count breakdown (16 senior students enrolled in active semester; 1,096 total admitted students on nominal roll).
- **Empirical Evidence**:
  - `test_defect_b_total_students_in_database` **PASSED**.
  - Output: "There are currently 16 registered senior students in the active academic database [db:v_students] (and 1,096 total admitted student records across all cohorts [db:v_admitted_students])."
  - String "Database department" completely eliminated.

---

### Defect C: Company Minimum CGPA Requirements
- **Problem**: Querying "What is the minimum CGPA required by each company?" returned 6.4 (which was the minimum student CGPA in the institution, rather than company thresholds).
- **Root Cause**: The router matched `"minimum cgpa"` to `student_aggregates` (aggregation over `students.cgpa`), failing to inspect the `companies` table.
- **Repair**:
  - In `app/database/query_templates.py`: Added template `query_company_cgpa_requirements`:
    ```sql
    SELECT company_id, name, min_cgpa, role, package_lpa, eligible_departments
    FROM companies
    ORDER BY min_cgpa ASC, name ASC;
    ```
  - In `app/core/orchestrator.py`: Routed questions mentioning minimum CGPA alongside company keywords to `query_company_cgpa_requirements`.
  - In `app/core/composer.py`: Rendered detailed breakdown of each company, role, package, and required CGPA threshold.
- **Empirical Evidence**:
  - `test_defect_c_minimum_cgpa_required_by_each_company` **PASSED**.
  - Output correctly listed TechNova Systems (8.5), Apex Innovations (8.0), CoreMech Dynamics (7.5), QuantFin Analytics (8.0).
  - Student aggregate 6.4 completely absent.

---

### Defect D: CGPA Strictly Above 8.5
- **Problem**: Querying "Find students whose CGPA is above 8.5" returned students with CGPA $\le 8.5$.
- **Root Cause**: Comparison operator in `app/core/query_spec.py` defaulted to `>=`.
- **Repair**:
  - Updated regex extraction in `app/core/router.py` to extract `cgpa_operator = ">"` when query contains `"above"` or `"greater than"`.
  - Enforced strict `clean_op = ">"` in SQL execution:
    ```sql
    SELECT student_id, name, department, semester, cgpa
    FROM students
    WHERE cgpa > ?
    ORDER BY cgpa DESC;
    ```
- **Empirical Evidence**:
  - `test_defect_d_cgpa_above_8_5_strict_filtering` **PASSED**.
  - Returned strictly students with CGPA > 8.5: STU012 (9.6), STU001 (9.4), STU004 (9.1), STU016 (9.0), STU008 (8.9), STU002 (8.7).
  - STU003 (7.8), STU006 (8.4), STU005 (6.9) strictly excluded.

---

### Defect E: Multi-Condition AND Logic (CGPA > 8.0 AND Attendance > 80%)
- **Problem**: Querying "Which students have a CGPA greater than 8.0 and attendance above 80%?" applied only the CGPA condition or returned incorrect results.
- **Root Cause**: System lacked a multi-metric relational query template capable of bridging student academic records and course attendance averages.
- **Repair**:
  - In `app/database/query_templates.py`: Added `query_students_by_multi_criteria`:
    ```sql
    SELECT 
        s.student_id,
        s.name,
        s.department,
        s.semester,
        s.cgpa,
        ROUND(AVG(a.attendance_percentage), 1) as avg_attendance,
        ROUND(MIN(a.attendance_percentage), 1) as min_attendance
    FROM students s
    JOIN attendance a ON s.student_id = a.student_id
    WHERE s.cgpa > ?
    GROUP BY s.student_id, s.name, s.department, s.semester, s.cgpa
    HAVING AVG(a.attendance_percentage) > ?
    ORDER BY s.cgpa DESC, avg_attendance DESC;
    ```
  - In `app/core/orchestrator.py`: Dispatched multi-metric slot combinations to `query_students_by_multi_criteria`.
- **Empirical Evidence**:
  - `test_defect_e_multi_criteria_cgpa_and_attendance` **PASSED**.
  - Returned candidates satisfying both criteria: STU012 (9.6, 97.5%), STU001 (9.4, 92.5%), STU004 (9.1, 96.3%), STU016 (9.0, 92.5%), STU008 (8.9, 92.5%), STU002 (8.7, 86.3%), STU006 (8.4, 88.8%), STU014 (8.2, 85.0%), STU011 (8.1, 87.5%).
  - STU005 (6.9), STU003 (7.8), STU009 (6.4) strictly excluded.

---

### Defect F: Unknown Student ID Clean Resolution
- **Problem**: Asking "What subjects and attendance does student 101 have?" caused either unhandled fallthrough or returned generic unsupported responses without identifying the student ID.
- **Root Cause**:
  1. Numbered format `"student 101"` was not normalized into canonical `"STU101"`.
  2. `ResolutionStatus.NOT_FOUND` was intercepted by generic refusal handlers rather than structured entity not-found handling.
- **Repair**:
  - In `app/core/router.py`: Added `STUDENT_NUM_PATTERN = re.compile(r"\bstudent\s*#?\s*(\d{1,4})\b", re.IGNORECASE)` normalizing `101` $\rightarrow$ `STU101`.
  - In `app/core/entities.py`: Clean resolution returning `ResolutionStatus.NOT_FOUND` when ID $\notin$ database.
  - In `app/core/orchestrator.py`: Specific student `NOT_FOUND` handler producing:
    `"No student record found with ID 'STU101' in institutional databases [db:students]. Verified active student IDs range from STU001 through STU016."` with citation `[db:students]`.
- **Empirical Evidence**:
  - `test_defect_f_unknown_student_id_101` **PASSED**.
  - No senior student records dumped; clear, accurate notification returned with citation.

---

### Defect G: Generic Placement Eligibility by CGPA
- **Problem**: Querying "Which students are eligible for a company requiring an 8.0 CGPA?" captured `"requiring"` as the company name, or triggered a company clarification prompt.
- **Root Cause**:
  1. The participle `"requiring"` was erroneously parsed as a company name.
  2. Conversation pre-processor intercepted queries matching "eligible for [term]" without recognizing numerical CGPA criteria.
- **Repair**:
  - In `app/core/router.py`: Added participles (`"requiring"`, `"offering"`, `"seeking"`, `"hiring"`) to excluded terms.
  - In `app/core/conversation.py`: Exempted queries specifying CGPA criteria (`"cgpa"`, `"threshold"`, `"cutoff"`, or decimal numbers) from company clarification interception.
  - In `app/database/query_templates.py`: Added `query_students_by_cgpa_criterion` returning eligible candidates with disclosure caveat:
    `"Note: This roster evaluates academic eligibility based solely on the specified 8.0 CGPA threshold. Final eligibility for a specific company also depends on company-specific department restrictions and technical skill assessments."`
- **Empirical Evidence**:
  - `test_defect_g_placement_eligibility_by_cgpa_criterion` **PASSED**.
  - Accurately listed academic candidates with CGPA $\ge 8.0$, accompanied by institutional company policy caveat.

---

## Verification Test Run Log

```text
============================= test session starts =============================
platform win32 -- Python 3.10.8, pytest-9.1.1, pluggy-1.6.0
rootdir: C:\Users\AnbuRithu\OneDrive\Desktop\amipo
collected 7 items

tests/test_database_defect_repairs.py::TestCriticalDatabaseDefectRepairs::test_defect_a_attendance_below_75_operator_and_deduplication PASSED [ 14%]
tests/test_database_defect_repairs.py::TestCriticalDatabaseDefectRepairs::test_defect_b_total_students_in_database PASSED [ 28%]
tests/test_database_defect_repairs.py::TestCriticalDatabaseDefectRepairs::test_defect_c_minimum_cgpa_required_by_each_company PASSED [ 42%]
tests/test_database_defect_repairs.py::TestCriticalDatabaseDefectRepairs::test_defect_d_cgpa_above_8_5_strict_filtering PASSED [ 57%]
tests/test_database_defect_repairs.py::TestCriticalDatabaseDefectRepairs::test_defect_e_multi_criteria_cgpa_and_attendance PASSED [ 71%]
tests/test_database_defect_repairs.py::TestCriticalDatabaseDefectRepairs::test_defect_f_unknown_student_id_101 PASSED [ 85%]
tests/test_database_defect_repairs.py::TestCriticalDatabaseDefectRepairs::test_defect_g_placement_eligibility_by_cgpa_criterion PASSED [100%]

======================== 7 passed, 1 warning in 3.10s =========================
```

---

## Conclusion
All seven critical database intelligence defects have been permanently repaired with deterministic parameterized logic, zero ungrounded fallthrough, and complete pandas oracle test equivalence.

