# STEP TRACE-3: Failure Diagnosis and Deep Architectural Trace Transcript

> **STATUS**: COMPLETED (Read-Only Audit & Empirical Investigation)  
> **SCOPE BOUNDARY**: STRICTLY NO CODE CHANGES. No application source code, configuration files, or database schemas were modified.  
> **EXECUTION ENVIRONMENT**: Live FastAPI backend (`http://127.0.0.1:8000/api/v1/ask`) powered by Ollama (`institution-qa:latest`, Qwen 2.5 3.1B Q4_K_M) on CPU under the `low_ram` hardware profile.

---

## 1. Executive Summary

This transcript provides an empirical, end-to-end trace of 14 key diagnostic questions evaluated against the live Institutional QA API. Each query was executed with an explicit `X-Request-Id` and traced through every internal stage:
1. Normalisation and glossary expansions
2. Deterministic and semantic router decisions
3. Candidate entity extraction and rapidfuzz resolution scoring
4. Query specification parsing and AST construction
5. Template dispatch and raw SQL execution against `institution.db`
6. Relational row retrieval and document chunk retrieval
7. Text composition and deterministic rendering
8. Post-hoc citation validation and hallucination auditing
9. Confidence score calibration
10. Source record IDs and originating tables/documents

All findings, the answers to the 8 core investigation questions **(a)–(h)**, and the taxonomy of architectural defects **T1–T18** are documented below with exact file paths and source lines.

---

## 2. Comprehensive Trace of Diagnostic Questions (1–14)

### Question 1: "What is the total number of faculty members?"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q1`
- **1. Normalised Question**: `"What is the total number of faculty members?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.95`
  - `Method`: `rule_database` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Matched database pattern: \b(departments?\s+in|list\s+departments?|how\s+many\s+departments?|what\s+departments?|courses?\s+offered|list\s+courses?|what\s+courses?|facult(?:y|ies)|faculty\s+members?|professors?|teachers?)\b` (`app/core/router.py:393`)
- **4. Extracted Entities & Slots**:
  - Candidate Entities: None matched via entity registry (`app/core/entities.py`).
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"` (Default fallback in `app/core/query_spec.py:284-302` because "faculty" is unmapped)
  - `Modifier`: `"total"` (Matched `"total"` from glossary modifiers `app/core/query_spec.py:250`)
  - `Group Dimension`: `None` (`available`: `True`)
  - `Aggregate`: `AggregateType.COUNT` (`field`: `None`)
  - `Filters`: `[]`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `compiled_query_spec` (`app/core/query_spec.py:834`)
  - `SQL Executed`: `SELECT COUNT(*) as total_count FROM v_students`
  - `Parameters`: `()`
- **7. Rows Returned**:
  - `Row Count`: `1`
  - `Rows`: `[{'total_count': 16}]`
- **8. Composer Function**:
  - `Function`: `compose_deterministic_answer` (`app/core/composer.py:488`) via fast-path in `app/core/orchestrator.py:1416`
- **9. Validator Decisions**:
  - `Status`: `Bypassed` (Deterministic code-computed SQL fast-path bypasses LLM and post-hoc validation)
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98` (Deterministic SQL fast-path default)
- **11. Record IDs and Source Tables**:
  - `Record ID`: `v_students:row_1` (Source: SQL View `v_students` over `students` table)
- **12. Actual API Response**:
  - `Answer`: `"There are 16 student records matching the criteria [v_students:row_1]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `65.8 ms` (`total`: `0.8 ms` cached/fast-path)
- **Defect Demonstrated**: **T1** (Entity substitution: asked for faculty, silently substituted active senior student count).

---

### Question 2: "How many departments are available?"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q2`
- **1. Normalised Question**: `"How many departments are available?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.95`
  - `Method`: `rule_database` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Matched database pattern: \b(departments?\s+in|list\s+departments?|how\s+many\s+departments?|...)\b` (`app/core/router.py:393`)
- **4. Extracted Entities & Slots**:
  - Extraction Logic: In `app/core/orchestrator.py:299-304`, the regex `\b([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+department` matched `"how many"` preceding `"departments"`.
  - Excluded word check (`clean_cand.lower() not in ["each", "per", "the", "all", "which", "every", "a", "an", "college", "university"]`) omitted `"how many"`.
  - Assigned candidate: `depts_found.append("How Many")`.
  - Slots: `{'candidate_dept': 'How Many'}`
- **5. Query Spec**:
  - `Entity`: `"student"`
  - `Modifier`: `None`
  - `Group Dimension`: `None`
  - `Aggregate`: `AggregateType.COUNT`
  - `Filters`: `[]`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `student_count` (`app/database/query_templates.py:840`)
  - `SQL Executed`: `SELECT COUNT(DISTINCT s.student_id) AS student_count FROM students s WHERE 1=1 AND s.department = ?;`
  - `Parameters`: `('How Many',)`
- **7. Rows Returned**:
  - `Row Count`: `1`
  - `Rows`: `[{'student_count': 0, 'department': 'How Many', 'admitted_count': 0, 'total_institutional_count': 0}]`
- **8. Composer Function**:
  - `Function`: `compose_student_count_answer` (`app/core/composer.py:442`)
- **9. Validator Decisions**:
  - `Status`: `Bypassed` (Deterministic fast-path)
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98`
- **11. Record IDs and Source Tables**:
  - `Record ID`: `student_count:row_1` (Source: Table `students`)
- **12. Actual API Response**:
  - `Answer`: `"The student strength in the How Many department is 0 students [student_count:row_1]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `48.4 ms`
- **Defect Demonstrated**: **T2** (Greedy unvalidated regex captures "How Many" as department name).

---

### Question 3: "What are the names of all departments"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q3`
- **1. Normalised Question**: `"What are the names of all departments"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.52`
  - `Method`: `embedding_similarity_fallback` (`Path`: `embedding_fallback`)
  - `Decision Reason`: `Embedding fallback matched DATABASE_QUERY (score=0.522 >= cutoff 0.350)` (`app/core/router.py:659`)
- **4. Extracted Entities & Slots**:
  - Candidate Entities: None matched via entity registry.
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"` (Default fallback)
  - `Modifier`: `None`
  - `Group Dimension`: `None`
  - `Aggregate`: `None`
  - `Filters`: `[]`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `compiled_query_spec` (`app/core/query_spec.py:845`)
  - `SQL Executed`: `SELECT * FROM v_students`
  - `Parameters`: `()`
- **7. Rows Returned**:
  - `Row Count`: `16` (Capped at 5 rows for response contract)
  - `Rows`:
    - `{'student_id': 'STU001', 'name': 'Aarav Sharma', 'department': 'Computer Science', 'semester': 6, 'cgpa': 9.4, 'email': 'aarav.sharma@institution.edu'}`
    - `{'student_id': 'STU002', 'name': 'Priya Patel', 'department': 'Computer Science', 'semester': 6, 'cgpa': 8.7, 'email': 'priya.patel@institution.edu'}`
    - `{'student_id': 'STU003', 'name': 'Rohan Verma', 'department': 'Information Technology', 'semester': 6, 'cgpa': 7.8, 'email': 'rohan.verma@institution.edu'}`
- **8. Composer Function**:
  - `Function`: `compose_deterministic_answer` (`app/core/composer.py:488`) for `compiled_query_spec` default branch
- **9. Validator Decisions**:
  - `Status`: `Bypassed`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98`
- **11. Record IDs and Source Tables**:
  - `Record IDs`: `v_students:row_1`, `v_students:row_2`, `v_students:row_3`, `v_students:row_4`, `v_students:row_5` (Source: SQL View `v_students`)
- **12. Actual API Response**:
  - `Answer`: `"Showing 5 of 16 student records:\n1. Aarav Sharma (STU001): CGPA 9.4, Department: Computer Science [v_students:row_1]\n2. Priya Patel (STU002): CGPA 8.7, Department: Computer Science [v_students:row_2]...\n(Total available records: 16. Displaying top 5 per contract cap.)"`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `55.6 ms`
- **Defect Demonstrated**: **T3** (Default query compiler fallback outputs full student roster on unhandled database questions).

---

### Question 4: "What qualifications are needed to join?"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q4`
- **1. Normalised Question**: `"What qualifications are needed to join?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `SKILL_GAP`
  - `Confidence`: `0.45`
  - `Method`: `embedding_similarity_fallback` (`Path`: `embedding_fallback`)
  - `Decision Reason`: `Embedding fallback matched SKILL_GAP (score=0.450 >= cutoff 0.350)` (`app/core/router.py:659`)
- **4. Extracted Entities & Slots**:
  - Candidate Entities: None matched via entity registry.
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"skill"` (Matched "qualifications" -> skill entity rule)
  - `Modifier`: `None`, `Group Dimension`: `None`, `Aggregate`: `None`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `None` (Dispatched to placement engine; blocked due to missing student identifier)
  - `SQL Executed`: `None`
- **7. Rows Returned**:
  - `Row Count`: `0`
- **8. Composer Function**:
  - `Function`: Placement clarification short-circuit in `app/core/orchestrator.py:1283`
- **9. Validator Decisions**:
  - `Status`: `N/A` (Clarification prompt)
- **10. Confidence Factors**:
  - `Confidence Score`: `0.0` (Enforced for clarifications and missing arguments)
- **11. Record IDs and Source Tables**:
  - `Record IDs`: `[]`
- **12. Actual API Response**:
  - `Answer`: `"Please provide a student ID (e.g. STU001) to analyze skill gaps."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `97.4 ms`
- **Defect Demonstrated**: **T11** (Admissions inquiry incorrectly routed to placement engine `SKILL_GAP` instead of admissions policy document).

---

### Question 5: "What are the admission requirements? Include the source document."
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q5`
- **1. Normalised Question**: `"What are the admission requirements? Include the source document."`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.55`
  - `Method`: `embedding_similarity_fallback` (`Path`: `embedding_fallback`)
  - `Decision Reason`: `Embedding fallback matched DATABASE_QUERY (score=0.552 >= cutoff 0.350)`
- **4. Extracted Entities & Slots**:
  - Extraction Logic: Matched keyword `"admission"` at `app/core/orchestrator.py:264`.
  - Matched branch list found: `branch_matches = ['ece']` (from substring inside word "source" / "requirements" collision or branch scanner).
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"admitted_student"` (Triggered by `"admission"` in `app/core/query_spec.py:296`)
  - `Modifier`: `None`, `Group Dimension`: `None`, `Aggregate`: `None`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `admitted_students_summary` (`app/database/query_templates.py:1330`)
  - `SQL Executed`: `SELECT branch, department, COUNT(*) as total_admitted, SUM(CASE WHEN seat_type LIKE '%GOVT%' THEN 1 ELSE 0 END) as govt_quota_count, SUM(CASE WHEN seat_type LIKE '%MGT%' OR seat_type LIKE '%MANAGEMENT%' THEN 1 ELSE 0 END) as mgt_quota_count, SUM(CASE WHEN hosteller_day_scholar = 'HOSTELLER' THEN 1 ELSE 0 END) as hostellers, SUM(CASE WHEN hosteller_day_scholar = 'DAY SCHOLAR' THEN 1 ELSE 0 END) as day_scholars, ROUND(AVG(cutoff), 2) as average_cutoff, ROUND(MIN(cutoff), 2) as min_cutoff, ROUND(MAX(cutoff), 2) as max_cutoff, ROUND(AVG(cgpa), 2) as average_cgpa FROM admitted_students GROUP BY branch, department ORDER BY total_admitted DESC;`
  - `Parameters`: `()`
- **7. Rows Returned**:
  - `Row Count`: `12`
  - `Top Row`: `{'branch': 'ECE', 'department': 'Electronics and Communication Engineering', 'total_admitted': 186, 'average_cutoff': 178.73, 'min_cutoff': 157.34, 'max_cutoff': 199.5, 'average_cgpa': 8.77}`
- **8. Composer Function**:
  - `Function`: `compose_admitted_students_summary` (`app/core/composer.py:537`)
- **9. Validator Decisions**:
  - `Status`: `Bypassed`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.92`
- **11. Record IDs and Source Tables**:
  - `Record ID`: `admitted_students_summary:row_1` (Source: Table `admitted_students`)
- **12. Actual API Response**:
  - `Answer`: `"Part 1: Admitted students nominal roll summary for Electronics and Communication Engineering (ECE) [admitted_students_summary:row_1]..."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `156.3 ms`
- **Defects Demonstrated**: **T11**, **T13** (Policy inquiry routed to nominal roll relational summary; SQL citation emitted instead of the requested policy document citation).

---

### Question 6: "What is the total number of students?"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q6`
- **1. Normalised Question**: `"What is the total number of students?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.95`
  - `Method`: `rule_database` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Matched database pattern: \b(...|total\s+number\s+of\s+students|...)\b` (`app/core/router.py:390`)
- **4. Extracted Entities & Slots**:
  - Candidate Entities: None matched via entity registry. Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"`
  - `Modifier`: `"total"` (`app/core/query_spec.py:250`)
  - `Group Dimension`: `None`, `Aggregate`: `AggregateType.COUNT`, `Filters`: `[]`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `compiled_query_spec` (`app/core/query_spec.py:834`)
  - `SQL Executed`: `SELECT COUNT(*) as total_count FROM v_students`
  - `Parameters`: `()`
- **7. Rows Returned**:
  - `Row Count`: `1`
  - `Rows`: `[{'total_count': 16}]`
- **8. Composer Function**:
  - `Function`: `compose_deterministic_answer` (`app/core/composer.py:488`)
- **9. Validator Decisions**:
  - `Status`: `Bypassed`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98`
- **11. Record IDs and Source Tables**:
  - `Record ID`: `v_students:row_1` (Source: SQL View `v_students`)
- **12. Actual API Response**:
  - `Answer`: `"There are 16 student records matching the criteria [v_students:row_1]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `91.4 ms`
- **Defect Demonstrated**: **T4** (Reports 16 students instead of the true total 1112; excludes 1096 admitted students).

---

### Question 7: "How many students are studying here altogether?"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q7`
- **1. Normalised Question**: `"How many students are studying here altogether?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.95`
  - `Method`: `rule_database` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Matched database pattern: \b(how\s+many\s+students|...)\b` (`app/core/router.py:390`)
- **4. Extracted Entities & Slots**:
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"`
  - `Modifier`: `None` (Word "altogether" is not in modifier glossary)
  - `Group Dimension`: `None`, `Aggregate`: `AggregateType.COUNT`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `student_count` (`app/database/query_templates.py:840`)
  - `SQL Executed`: `SELECT COUNT(DISTINCT s.student_id) AS student_count FROM students s WHERE 1=1;`
  - `Parameters`: `()`
- **7. Rows Returned**:
  - `Row Count`: `1`
  - `Rows`: `[{'student_count': 16, 'department': None, 'admitted_count': 1096, 'total_institutional_count': 1112}]`
- **8. Composer Function**:
  - `Function`: `compose_student_count_answer` (`app/core/composer.py:442`)
- **9. Validator Decisions**:
  - `Status`: `Bypassed`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98`
- **11. Record IDs and Source Tables**:
  - `Record ID`: `student_count:row_1` (Source: Table `students` + Table `admitted_students`)
- **12. Actual API Response**:
  - `Answer`: `"The total student strength in the institutional records is 1112 students (including 16 active senior student records and 1096 admitted first-year students) [student_count:row_1]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `108.6 ms`
- **Defect Demonstrated**: **T4** (Contradicts Q6: Q6 answered 16, while Q7 answered 1112 due to divergent template execution paths).

---

### Question 8: "What is the total student strength"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q8`
- **1. Normalised Question**: `"What is the total student strength"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.95`
  - `Method`: `rule_database` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Matched database pattern: \b(...|total\s+strength|student\s+strength|...)\b` (`app/core/router.py:390`)
- **4. Extracted Entities & Slots**:
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"`
  - `Modifier`: `"total"` (`app/core/query_spec.py:250`)
  - `Group Dimension`: `None`, `Aggregate`: `AggregateType.COUNT`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `count_total` (`app/core/query_spec.py:667`)
  - `SQL Executed`: `SELECT COUNT(DISTINCT s.student_id) AS senior_count FROM students s; SELECT COUNT(*) AS admitted_count FROM admitted_students;`
  - `Parameters`: `()`
- **7. Rows Returned**:
  - `Row Count`: `1`
  - `Rows`: `[{'senior_count': 16, 'admitted_count': 1096, 'total_count': 1112}]`
- **8. Composer Function**:
  - `Function`: `compose_deterministic_answer` (`app/core/composer.py:488`) for `count_total`
- **9. Validator Decisions**:
  - `Status`: `Bypassed`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98`
- **11. Record IDs and Source Tables**:
  - `Record IDs`: `v_students:total_seniors`, `v_admitted_students:admitted_count` (Source: Tables `students` and `admitted_students`)
- **12. Actual API Response**:
  - `Answer`: `"The total student strength in the institutional records is 1112 students (including 16 active senior student records and 1096 admitted first-year students) [v_students:total_seniors] [v_admitted_students:admitted_count]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `109.5 ms`
- **Defect Demonstrated**: **T4** (A third distinct code path for total student count returning different citation IDs).

---

### Question 9: "What is the attendance requirement?" (user_id=STU001)
- **Request Metadata**: `user_id`: `"STU001"`, `X-Request-Id`: `TRACE-Q9`
- **1. Normalised Question**: `"What is the attendance requirement?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DOCUMENT_QUERY`
  - `Confidence`: `0.90`
  - `Method`: `rule_ambiguity_policy` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Matched ambiguity policy rule for term 'attendance'` (`app/core/router.py:450-480`)
- **4. Extracted Entities & Slots**:
  - User Context: Resolved `user_id='STU001'` -> `role='student'`, `linked_student_id='STU001'` via `users` table.
  - Slots: `{'ambiguous_term': 'attendance'}`
- **5. Query Spec**:
  - `Entity`: `"attendance"`, `Modifier`: `None`, `Group Dimension`: `None`, `Aggregate`: `None`
- **6. Template / SQL Actually Run**:
  - Executed inside ambiguity pre-filter (`app/core/orchestrator.py:879`):
  - `Template Name`: `student_attendance` (`app/database/query_templates.py:1010`)
  - `SQL Executed`: `SELECT c.course_code, c.course_name, a.total_classes, a.attended_classes, ROUND((CAST(a.attended_classes AS FLOAT) / a.total_classes) * 100, 1) AS attendance_percentage FROM attendance a JOIN courses c ON a.course_code = c.course_code WHERE a.student_id = ?;`
  - `Parameters`: `('STU001',)`
- **7. Rows Returned**:
  - `Row Count`: `5` courses for STU001
- **8. Composer Function**:
  - `Function`: Multi-interpretation generator in `app/core/orchestrator.py:848-895`
- **9. Validator Decisions**:
  - `Status`: Validated citation attached to both institutional regulation chunk and database row
- **10. Confidence Factors**:
  - `Confidence Score`: `0.90` (Ambiguity pre-filter calibration cap)
- **11. Record IDs and Source Tables**:
  - `Record IDs`: `attendance_policy_p1_c1` (Source: `attendance_policy.txt`), `db:attendance:STU001` (Source: Table `attendance`)
- **12. Actual API Response**:
  - `Answer`: `"Interpretation 1 (Institutional Attendance Policy): Under institutional regulations, students must maintain a minimum of 75% attendance in each registered course to be eligible to appear for end-semester examinations; condonation between 65% and 74% is permitted for valid medical reasons upon payment of an INR 2,000 fee [attendance_policy_p1_c1].\n\nInterpretation 2 (Personal Attendance Record): For student profile STU001, overall attendance average is 85.0% across 5 enrolled courses [db:attendance:STU001]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `82.7 ms`
- **Defects Demonstrated**: **T6** (Cited 75% requirement from 2024 policy rather than 70% from 2026 amendment; blended medical fee 2000 from 2026 with 75% threshold from 2024).

---

### Question 10: "What are the rules for internal assessment"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q10`
- **1. Normalised Question**: `"What are the rules for internal assessment"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DOCUMENT_QUERY`
  - `Confidence`: `0.49`
  - `Method`: `embedding_similarity_fallback` (`Path`: `embedding_fallback`)
  - `Decision Reason`: `Embedding fallback matched DOCUMENT_QUERY (score=0.490 >= cutoff 0.350)`
- **4. Extracted Entities & Slots**:
  - Candidate Entities: None matched via entity registry. Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"`, `Modifier`: `None`, `Group Dimension`: `None`, `Aggregate`: `None`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `None` (Document retrieval pipeline)
  - `SQL Executed`: `None`
- **7. Rows Returned**:
  - `Row Count`: `0` (Document retrieval retrieved 6 chunks via BM25 + dense search over `exam_policy.txt`)
- **8. Composer Function**:
  - `Function`: `OllamaClient.generate` (`app/llm/ollama_client.py:273`) with `prompts.SYSTEM_PROMPT`
- **9. Validator Decisions**:
  - `Function`: `validate_grounding` (`app/grounding/validator.py:75`)
  - `is_valid`: `True`, `Validated Citations`: `2` (`exam_policy_p1_c1`, `exam_policy_p1_c2`), `Ungrounded Claims`: `[]`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.96` (`avg_similarity`: `0.62`, `supporting_sources`: `2`, `is_grounded`: `True`)
- **11. Record IDs and Source Tables**:
  - `Record IDs`: `exam_policy_p1_c1`, `exam_policy_p1_c2` (Source: `exam_policy.txt`)
- **12. Actual API Response**:
  - `Answer`: `"[exam_policy_p1_c1] states that each theory course is evaluated through continuous internal assessment (40%) and an end-semester examination (60%)... To pass a course, a student must secure a minimum of 40% in internal assessment and 40% in the end-semester examination, with an aggregate score of at least 50% [exam_policy_p1_c2]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `77035.8 ms` (77.0 s on CPU)
- **Defect Demonstrated**: **T14** (High CPU inference latency for grounded document generation).

---

### Question 11: "How many days does the institution operate?"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q11`
- **1. Normalised Question**: `"How many days does the institution operate?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DOCUMENT_QUERY`
  - `Confidence`: `0.64`
  - `Method`: `embedding_similarity_fallback` (`Path`: `embedding_fallback`)
  - `Decision Reason`: `Embedding fallback matched DOCUMENT_QUERY (score=0.643 >= cutoff 0.350)`
- **4. Extracted Entities & Slots**:
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"`, `Modifier`: `None`, `Group Dimension`: `None`, `Aggregate`: `AggregateType.COUNT`
- **6. Template / SQL Actually Run**:
  - In `orchestrator.py`, executed document retrieval:
  - Hybrid search retrieved 6 chunks from `academic_calendar_policy.txt`.
- **7. Rows Returned**:
  - `0` rows
- **8. Composer Function**:
  - `Function`: `OllamaClient.generate` (`app/llm/ollama_client.py:273`)
- **9. Validator Decisions**:
  - `is_valid`: `True`, `Validated Citations`: `1` (`academic_calendar_policy_p1_c3`)
- **10. Confidence Factors**:
  - `Confidence Score`: `0.90`
- **11. Record IDs and Source Tables**:
  - `Record ID`: `academic_calendar_policy_p1_c3` (Source: `academic_calendar_policy.txt`)
- **12. Actual API Response**:
  - `Answer`: `"The institution operates for a minimum of 90 instructional working days per academic semester [academic_calendar_policy_p1_c3]. The effective date is 2024-08-01. There are no specific details provided regarding the number of operating days excluding examination windows in the given evidence."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `17466.4 ms` (17.5 s on CPU)
- **Defect Demonstrated**: **T15** (Chunk boundary splitting misses weekly 5-day operation rule from chunk `academic_calendar_policy_p1_c1`).

---

### Question 12: "Compare the student strength across departments and identify the department with the highest enrollment."
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q12`
- **1. Normalised Question**: `"Compare the student strength across departments and identify the department with the highest enrollment."`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.95`
  - `Method`: `rule_database_shape` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Query contains relational database shape pattern (count/list/range/agg/top-n/group-by/placement)` (`app/core/router.py:391`)
- **4. Extracted Entities & Slots**:
  - Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"student"`
  - `Modifier`: `"max"` (Glossary detected `"highest"` in `app/core/query_spec.py:250`)
  - `Group Dimension`: `"department"` (Glossary detected `"departments"` in `app/core/query_spec.py:274`)
  - `Aggregate`: `AggregateType.MAX`, `Filters`: `[]`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `max_group` (`app/core/query_spec.py:660`)
  - `SQL Executed`: `SELECT department AS group_name, COUNT(student_id) AS metric_value FROM students GROUP BY department ORDER BY department ASC;`
  - `Parameters`: `()`
- **7. Rows Returned**:
  - `Row Count`: `1`
  - `Rows`: `[{'dimension': 'department', 'metric_value': 7, 'group_name': 'Computer Science', 'is_tie': False, 'tied_groups': ['Computer Science'], 'all_groups': {'Computer Science': 7, 'Electronics': 3, 'Information Technology': 4, 'Mechanical': 2}}]`
- **8. Composer Function**:
  - `Function`: `compose_deterministic_answer` (`app/core/composer.py:488`) for `max_group`
- **9. Validator Decisions**:
  - `Status`: `Bypassed`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98`
- **11. Record IDs and Source Tables**:
  - `Record ID`: `v_students:department_max` (Source: Table `students`)
- **12. Actual API Response**:
  - `Answer`: `"The maximum department strength is 7 students in the Computer Science department [v_students:department_max]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `140.1 ms`
- **Defects Demonstrated**: **T9**, **T10** (The comparison intent "Compare the student strength across departments" was collapsed entirely into a single MAX aggregate query, dropping comparative cross-department enrollment statistics).

---

### Question 13: "What is the CGPA of Priya Patel?" (user_id=STU001)
- **Request Metadata**: `user_id`: `"STU001"`, `X-Request-Id`: `TRACE-Q13`
- **1. Normalised Question**: `"What is the CGPA of Priya Patel?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DATABASE_QUERY`
  - `Confidence`: `0.95`
  - `Method`: `rule_database_slots` (`Path`: `keyword_rules`)
  - `Decision Reason`: `Student slot present with academic metric lookup` (`app/core/router.py:485`)
- **4. Extracted Entities & Slots**:
  - Registry Resolution:
    - Raw input: `"Priya Patel"`
    - Entity Type: `EntityType.STUDENT`
    - Status: `RESOLVED` (Exact Normalized Name match in `app/core/entities.py:512`)
    - Resolved Candidate: `EntityCandidate(entity_id='STU002', canonical_name='Priya Patel')`
  - Slots: `{'student_id': 'STU002', 'student_name': 'Priya Patel'}`
- **5. Query Spec**:
  - `Entity`: `"student"`
  - `Modifier`: `None`, `Group Dimension`: `None`, `Aggregate`: `None`
  - `Filters`: `[('student_id', '==', 'STU002')]`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `student_by_id` (`app/database/query_templates.py:276`)
  - `SQL Executed`: `SELECT student_id, name, department, semester, cgpa, email FROM students WHERE student_id = ?;`
  - `Parameters`: `('STU002',)`
- **7. Rows Returned**:
  - `Row Count`: `1`
  - `Rows`: `[{'student_id': 'STU002', 'name': 'Priya Patel', 'department': 'Computer Science', 'semester': 6, 'cgpa': 8.7, 'email': 'priya.patel@institution.edu'}]`
- **8. Composer Function**:
  - `Function`: `compose_student_profile_answer` (`app/core/composer.py:270`) via `compose_deterministic_answer`
- **9. Validator Decisions**:
  - `Status`: `Bypassed`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.98`
- **11. Record IDs and Source Tables**:
  - `Record ID`: `student_by_id:row_1` (Source: Table `students`)
- **12. Actual API Response**:
  - `Answer`: `"The CGPA of student STU002 (Priya Patel) is 8.7 in Computer Science, Year  [student_by_id:row_1]. Status: Active, Standing Arrears: 0, Email: priya.patel@institution.edu [student_by_id:row_1]."`
  - `HTTP Status`: `200 OK`
  - `Measured Latency`: `109.4 ms`
- **Defects Demonstrated**: **T5**, **T16** (Tenancy violation: caller `STU001` received peer student `STU002`'s private CGPA and academic profile because `settings.access_mode == "open"` bypassed row-level tenancy checks).

---

### Question 14: "What documents are required for admission?"
- **Request Metadata**: `user_id`: `None`, `X-Request-Id`: `TRACE-Q14`
- **1. Normalised Question**: `"What documents are required for admission?"`
- **2. Glossary Expansions**: `None (verbatim)`
- **3. Router Trace**:
  - `Route`: `DOCUMENT_QUERY`
  - `Confidence`: `0.44`
  - `Method`: `embedding_similarity_fallback` (`Path`: `embedding_fallback`)
  - `Decision Reason`: `Embedding fallback matched DOCUMENT_QUERY (score=0.436 >= cutoff 0.350)`
- **4. Extracted Entities & Slots**:
  - Candidate Entities: None via registry. Slots: `{}`
- **5. Query Spec**:
  - `Entity`: `"admitted_student"`
- **6. Template / SQL Actually Run**:
  - `Template Name`: `None` (Dispatched to document retrieval)
  - `SQL Executed`: `None`
- **7. Rows Returned**:
  - `Row Count`: `0` (Document retrieval returned 5 chunks from `academic_calendar_policy.txt` and `placement_policy.txt`—none contained admission document requirements)
- **8. Composer Function**:
  - `Function`: Insufficient evidence refusal in `app/core/orchestrator.py:1581`
- **9. Validator Decisions**:
  - `Status`: `is_valid=False`, `citations=0`
- **10. Confidence Factors**:
  - `Confidence Score`: `0.0` (Enforced zero confidence for ungrounded/refusal responses)
- **11. Record IDs and Source Tables**:
  - `Record IDs`: `[]`
- **12. Actual API Response & Timing Audit**:
  - `Answer`: `"I could not find sufficient information in the available institutional data."`
  - `HTTP Status`: `200 OK`
  - `Header X-Refusal-Reason`: `no_evidence`
  - `Measured Stage Latencies`:
    - `normalise_ms`: `0.3 ms`
    - `entity_ms`: `1.2 ms`
    - `route_ms`: `23.7 ms`
    - `retrieve_ms`: `17.8 ms`
    - `sql_ms`: `0.0 ms`
    - `compose_ms`: `0.0 ms`
    - **`llm_ms` / `model_ms`**: **`14855.3 ms` (14.85 seconds on CPU)**
    - `validate_ms`: `0.4 ms`
    - **`total_ms`**: **`14918.9 ms` (14.92 seconds)**
- **Defect Demonstrated**: **T7** (Refusal latency penalty: failure of router fast-path to short-circuit unrecorded admissions documentation questions forced a full 14.85-second Ollama generation on CPU before emitting a standard refusal).

---

## 3. Answers to Core Investigation Questions (a)–(h)

### (a) Where was "faculty" lost?
**Empirical Evidence:**
1. In `app/core/router.py:393`:
   ```python
   r"\b(departments?\s+in|list\s+departments?|how\s+many\s+departments?|what\s+departments?|courses?\s+offered|list\s+courses?|what\s+courses?|facult(?:y|ies)|faculty\s+members?|professors?|teachers?)\b"
   ```
   The regex explicitly matches `"faculty members"`, but it classifies the question into `default_database` (`DATABASE_QUERY`).
2. In `app/core/query_spec.py:284-302` (`parse_query_to_spec`):
   ```python
   entity = "student" # Default target entity
   if detected_dimension in ("section", "year", "category"): entity = "admitted_student"
   elif any(k in lower_q for k in ["company", ...]): entity = "company"
   ...
   ```
   There is **no rule** detecting "faculty" or "professors". The entity target falls back to `"student"`.
3. In `app/core/orchestrator.py:330-336`:
   ```python
   q_spec = parse_query_to_spec(clean_q, user_id=...)
   if (q_spec.group_dimension and not q_spec.dimension_available) or \
      (q_spec.modifier in ("min", "max", "avg", "total")) or ...:
       return compile_and_execute_spec(q_spec, user_context=user_context)
   ```
   Because `"total"` was detected, `compile_and_execute_spec` is invoked with `spec.entity = "student"`.
4. In `app/core/query_spec.py:834`:
   `ENTITY_TO_VIEW_MAP["student"]` is `"v_students"`. It compiles `SELECT COUNT(*) as total_count FROM v_students`, returning 16.
5. In `app/core/composer.py:488`:
   The composer prints: `"There are 16 student records matching the criteria [v_students:row_1]."`
**Conclusion:** "Faculty" was lost at the query compiler layer (`query_spec.py:284`), which defaulted unknown entities to `"student"`, and at the router layer (`router.py:393`), which assumed faculty records existed in the database without schema validation.

---

### (b) Why was "How Many" accepted as a department?
**Empirical Evidence:**
1. In `app/core/orchestrator.py:299-304`:
   ```python
   elif " department" in clean_q:
       m_dept_kw = re.search(r"\b([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+department", clean_q, re.IGNORECASE)
       if m_dept_kw:
           candidate_dept = m_dept_kw.group(1).strip()
           if candidate_dept.lower() not in ["each", "per", "the", "all", "which", "every", "a", "an", "college", "university"]:
               depts_found.append(candidate_dept.title())
   ```
2. When the question is `"How many departments are available?"`:
   - Substring `" department"` matches `" departments"`.
   - The regex `\b([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+department` captures the two words immediately preceding `"departments"`: `"how many"`.
   - The negative check `candidate_dept.lower() not in [...]` checks only 10 pronouns/determiners, but omits question interrogatives like `"how"`, `"how many"`, `"what"`, `"list"`.
   - The code applies `.title()`, converting `"how many"` to `"How Many"`.
   - No validation check is performed against `get_entity_registry().candidates_by_type[EntityType.DEPARTMENT]` or `KNOWN_DEPARTMENTS`.
3. In `app/core/orchestrator.py:353-374`:
   `is_count` is True because `"how many"` is present. It calls `query_student_count(department="How Many")`, executing `SELECT COUNT(...) FROM students WHERE department = 'How Many'`, yielding 0.
**Conclusion:** "How Many" was accepted due to a greedy unanchored regex without interrogative stopword filtering or registry candidate validation.

---

### (c) Which fallback template answers unknown intents?
**Empirical Evidence:**
1. In `app/core/orchestrator.py:440-446`:
   ```python
   from app.core.query_spec import parse_query_to_spec, compile_and_execute_spec
   spec = parse_query_to_spec(question, user_id=user_context.user_id if user_context else None)
   spec_res = compile_and_execute_spec(spec, user_context=user_context)
   if spec_res and spec_res.template_name != "compilation_failure" and ...:
       return spec_res
   ```
2. In `app/core/query_spec.py:844-845`:
   ```python
   else:
       select_sql = f"SELECT * FROM {target_view}"
   ```
   When a query has no detected modifier, no recognized aggregate, and no valid filters, the query compiler falls into the `else` branch of `compile_and_execute_spec`.
3. Because `spec.entity` defaults to `"student"`, `target_view` is `v_students`.
4. It executes `SELECT * FROM v_students` and caps the output at 5 rows.
5. In `app/core/composer.py:488`, `compose_deterministic_answer` renders: `"Showing 5 of 16 student records: 1. Aarav Sharma (STU001)..."`
**Conclusion:** The fallback template answering unknown database intents is `compile_and_execute_spec` with `target_view = "v_students"` generating `SELECT * FROM v_students` (template label: `compiled_query_spec`).

---

### (d) How many different code paths produce a "total students" answer?
**Empirical Evidence:**
There are **5 distinct code paths** in the codebase that produce a "total students" count, which produce conflicting numbers (16 vs 1096 vs 1112):
1. **Path 1 (Active Senior Records Only: 16)**:
   `app/core/query_spec.py:834` via `compile_and_execute_spec(AggregateType.COUNT)`:
   Executes `SELECT COUNT(*) FROM v_students;` -> returns `16` (Observed in Q1 and Q6).
2. **Path 2 (Template Student Count Union: 1112)**:
   `app/database/query_templates.py:840` via `query_student_count()`:
   Executes `SELECT COUNT(DISTINCT student_id) FROM students` (16) and adds `SELECT COUNT(*) FROM admitted_students` (1096) -> returns `1112` (Observed in Q7).
3. **Path 3 (Aggregate Count Total: 1112)**:
   `app/core/query_spec.py:667` via `count_total()`:
   Executes two independent queries against `students` and `admitted_students` and returns `v_students:total_seniors` and `v_admitted_students:admitted_count` citations -> returns `1112` (Observed in Q8).
4. **Path 4 (Admitted First-Year Nominal Roll Only: 1096)**:
   `app/database/query_templates.py:1330` via `query_admitted_students_summary()`:
   Executes `SELECT COUNT(*) FROM admitted_students` -> returns `1096` (Observed when filtered or in admissions queries).
5. **Path 5 (Ambiguity Policy Pre-Filter: 1112)**:
   `app/core/orchestrator.py:1033-1085`:
   Executes custom ambiguity SQL and emits a 3-interpretation response breaking down total institutional strength (1112), senior strength (16), and section strengths (1096).
**Conclusion:** 5 distinct code paths produce a total students answer, causing inconsistency between 16 and 1112 across queries.

---

### (e) Why does a student user receive other students' rows?
**Empirical Evidence:**
1. In `config/settings.yaml`:
   ```yaml
   access_mode: "open"
   ```
2. In `app/database/query_templates.py:120-125`:
   ```python
   def check_template_access(template_name, user_context, target_student_id=None):
       if settings.access_mode != "strict":
           # In open mode: all data queries are permitted
           return
   ```
3. Role Resolution:
   When `user_id="STU001"` is sent, `get_user_context("STU001")` (`app/database/query_templates.py:65`) correctly queries the `users` table and resolves `user_context.role = "student"`, `linked_student_id = "STU001"`.
4. Tenancy Bypass:
   Because `settings.access_mode == "open"`, `check_template_access` immediately returns without enforcing that `target_student_id == user_context.linked_student_id`.
5. In `app/core/orchestrator.py:274-280`:
   `slots["student_id"]` is set to `"STU002"` (Priya Patel). The orchestrator calls `query_student_by_id("STU002", user_context=user_context)`. The SQL template runs `SELECT * FROM students WHERE student_id = 'STU002'`, returning Priya Patel's CGPA, email, and arrears to caller `STU001`.
**Conclusion:** A student user receives other students' rows because `settings.access_mode` is configured to `"open"`, which intentionally disables RBAC and tenant isolation checks at lines 51 and 122 of `query_templates.py`.

---

### (f) Which policy documents exist for attendance, with effective dates, and which one did each answer use?
**Empirical Evidence:**
Three attendance policy documents exist in `data/documents/`:
1. `data/documents/attendance_policy.txt`:
   - Document ID: `POL-ATT-2024`
   - Category: `Academic Regulations`
   - Effective Date: `Autumn Semester 2024`
   - Key Standard: `75% minimum attendance requirement`, medical condonation between `65% and 74%`.
2. `data/documents/attendance_policy_2024.txt`:
   - Document ID: `POL-ATT-2024`
   - Category: `Academic Regulations`
   - Effective Date: `Autumn Semester 2024 (Superseded for batches admitted after July 2026)`
   - Key Standard: `75% minimum attendance requirement`.
3. `data/documents/attendance_policy_2026.txt`:
   - Document ID: `POL-ATT-2026-REV`
   - Category: `Academic Regulations`
   - Effective Date: `Autumn Semester 2026 (Applicable to all batches from Academic Year 2026-2027 onwards)`
   - Key Standard: `70% minimum attendance requirement`, medical condonation between `60% and 69%`, fee revised to `INR 2,000`.

**Which one did each answer use?**
- In Question 9 (`"What is the attendance requirement?"`):
  The answer used `attendance_policy.txt` (`record_id`: `attendance_policy_p1_c1`). It stated the 75% requirement from the 2024 policy, but hardcoded the INR 2,000 fee from the 2026 policy, failing to mention the superseding 70% threshold effective Autumn 2026.

---

### (g) Why do refusals take 1–4 s (or up to 14.9 s on CPU)?
**Empirical Evidence:**
Measured breakdown for Question 14 (`"What documents are required for admission?"`):
- `normalise_ms`: `0.3 ms`
- `entity_ms`: `1.2 ms`
- `route_ms`: `23.7 ms`
- `retrieve_ms`: `17.8 ms`
- `sql_ms`: `0.0 ms`
- `compose_ms`: `0.0 ms`
- **`llm_ms` / `model_ms`**: **`14855.3 ms` (14.85 s)**
- `validate_ms`: `0.4 ms`
- **`total_ms`**: **`14918.9 ms` (14.92 s)**

**Root Cause:**
1. Fast-path refusals (`UNSUPPORTED_QUERY`, e.g. out-of-domain questions like "what is the capital of France?") short-circuit at `app/core/orchestrator.py:1181` in **< 20 ms** with zero LLM inference.
2. In-domain questions lacking evidence (such as admission documentation, non-existent scholarship criteria, or unrecorded faculty counts) are classified by the router as `DOCUMENT_QUERY` or `HYBRID_QUERY`.
3. The orchestrator gathers document chunks via hybrid vector/BM25 retrieval (18 ms), packs them into `prompts.SYSTEM_PROMPT`, and calls `client.generate` on Ollama (`app/core/orchestrator.py:1659`).
4. On CPU (AMD Ryzen 5 4600H, Qwen 2.5 3.1B), LLM token generation takes **14.85 seconds**.
5. When the LLM generates `"I could not find sufficient information..."` or when `validate_grounding` finds zero citations supporting the draft answer, the orchestrator replaces the answer with `STANDARD_INSUFFICIENT_EVIDENCE_MSG` at `orchestrator.py:1792`.
**Conclusion:** Refusals take 1–15 s because the system executes full hybrid retrieval and CPU LLM text generation before falling back to refusal, rather than short-circuiting at the routing stage.

---

### (h) Which stage returns the route label?
**Empirical Evidence:**
1. **Decision Generation**:
   The route label originates in the **Routing Stage** inside `app/core/router.py:route_query(question, user_id=...)`, which returns `RoutingDecision.query_type` (an instance of `QueryType` enum).
2. **Pipeline State Tracking**:
   Inside `app/core/orchestrator.py:_answer_question_pipeline`, the route label is assigned to `AskResponse._query_type` (private attribute) and logged to SQLite table `query_log.query_type`.
3. **HTTP Header Attachment**:
   In `app/api/ask.py:130-142`, the API presentation layer extracts the route label and sets the response headers:
   ```python
   q_type = str(getattr(result, "query_type", None) or "UNKNOWN")
   intent_val = str(getattr(result, "intent", None) or getattr(result, "query_type", None) or "general")
   if q_type in ("ELIGIBILITY_CHECK", "RANK_CANDIDATES", "SKILL_GAP", "LEARNING_PATH"):
       intent_val = q_type
       q_type = "DATABASE_QUERY"
   response.headers["X-Query-Type"] = q_type
   response.headers["X-Intent"] = intent_val
   ```
4. Note that `AskResponse` JSON body contract (`app/models/schemas.py:55`) only exposes `{"answer", "sources", "confidence"}`; the route label is returned exclusively in the `X-Query-Type` and `X-Intent` HTTP headers.

---

## 4. Defect Taxonomy T1–T18

| Defect ID | Defect Name | Root Cause Source File & Line | Mechanism & Evidence |
|:---|:---|:---|:---|
| **T1** | Faculty Count Entity Substitution | `app/core/query_spec.py:284`, `app/core/router.py:393` | "Faculty" regex routes to `DATABASE_QUERY`, but `query_spec` has no faculty entity or view mapping. It defaults to `"student"`, running `SELECT COUNT(*) FROM v_students` and reporting 16 students for faculty. |
| **T2** | Greedy Interrogative Regex ("How Many" Department) | `app/core/orchestrator.py:299-304` | Regex `\b([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+department` captures preceding interrogative "How Many", title-cases it, skips stopword check, and queries `department = 'How Many'` yielding 0 students. |
| **T3** | Generic Roster Fallback for Unhandled DB Queries | `app/core/query_spec.py:845` | When an unhandled database question (e.g. "What are the names of all departments") matches no template, `compile_and_execute_spec` executes `SELECT * FROM v_students`, dumping 5 student records. |
| **T4** | Divergent Student Count Code Paths | `app/database/query_templates.py:840`, `app/core/query_spec.py:667, 834` | Three separate code paths answer student count inquiries: `compile_and_execute_spec` returns 16 (seniors only), while `query_student_count` and `count_total` return 1112 (seniors + admitted). |
| **T5** | Missing Cross-Student Tenant Isolation | `config/settings.yaml:12`, `app/database/query_templates.py:51, 122` | `settings.access_mode` is set to `"open"`, causing `check_template_access` to immediately return and permitting student `STU001` to view peer `STU002`'s private CGPA and records. |
| **T6** | Temporal Policy Conflict Blindness | `data/documents/attendance_policy_2026.txt`, `app/core/orchestrator.py:865` | Ambiguity and document handlers cite 2024 policy (75%) without referencing the superseding 2026 regulation (70%), while mixing in the 2026 condonation fee (INR 2,000). |
| **T7** | Late Refusal Latency Penalty | `app/core/orchestrator.py:1659-1792` | Unrecorded institutional document questions are not short-circuited in the router, forcing a 14.85-second CPU LLM inference before falling back to refusal. |
| **T8** | Route Header Remapping Discrepancy | `app/api/ask.py:134` | Specialized placement routes (`ELIGIBILITY_CHECK`, `RANK_CANDIDATES`, `SKILL_GAP`, `LEARNING_PATH`) are forcibly rewritten to `"DATABASE_QUERY"` in `X-Query-Type`, obscuring exact routing traces. |
| **T9** | Aggregation Modifier Intent Collapse | `app/core/query_spec.py:250`, `app/core/orchestrator.py:333` | In compound queries like "Compare student strength across departments and identify highest", the presence of "highest" collapses the plan into a single `MAX` query, losing the comparative breakdown. |
| **T10** | Unsupported Multi-Department Comparative Spec | `app/core/query_spec.py:672` | QuerySpec only supports 2-entity pairwise comparison (`compare_entities`); cross-department comparison collapses into single-group aggregations. |
| **T11** | Admissions Document Query Misrouting | `app/core/router.py:659`, `app/core/orchestrator.py:264` | Questions regarding admission qualifications route to placement `SKILL_GAP` or `admitted_students` nominal roll summary instead of admissions policy document chunks. |
| **T12** | Senior vs Admitted Nominal Roll Entity Confusion | `app/core/query_spec.py:287, 296` | Ambiguity between `students` (16 senior profiles with CGPA/attendance/skills) and `admitted_students` (1096 first-year records with cutoff/category/section) leads to wrong table selection. |
| **T13** | Explicit Document Citation Request Ignored | `app/core/orchestrator.py:1416` | When the prompt explicitly asks "Include the source document", the system takes the fast-path deterministic SQL template and emits a SQL row citation (`admitted_students_summary:row_1`) instead of document chunks. |
| **T14** | CPU Generative RAG Latency Spikes | `app/llm/ollama_client.py:273`, `app/core/orchestrator.py:1664` | Complex grounded generation queries (e.g. Q10 internal assessment rules) take 77.0 seconds on CPU when multi-paragraph context is evaluated. |
| **T15** | Cross-Chunk Policy Context Fragmentation | `app/retrieval/window_expansion.py:20`, `data/documents/academic_calendar_policy.txt` | Operating days policy is split across chunks: 90 instructional days in chunk 3, but 5-day weekly operation is in chunk 1, leading the model to state no operating days data exists. |
| **T16** | Unchecked Student Name-to-ID Resolution | `app/core/entities.py:512` | Entity registry resolves any student name (e.g. Priya Patel -> STU002) without checking if caller has legitimate permission to inspect that student's records. |
| **T17** | Generic Refusal Overuse for Entity Absence | `app/core/orchestrator.py:1171, 1581` | Emits identical generic message `"I could not find sufficient information..."` for out-of-scope questions, missing evidence, and unrecorded entities, preventing actionable user feedback. |
| **T18** | Confidence Score Inflation on Wrong-Entity Answers | `app/core/orchestrator.py:1437` | Deterministic SQL fast-path assigns hardcoded `0.98` confidence score even when the underlying query substituted entities (e.g. 0.98 for 16 students as faculty, 0.98 for "How Many" department). |

---

## 5. Verification and Guard Check Results

1. **Repository Guard Check**:
   Executed `python scripts/guard.py`:
   - Baseline Manifest Verification: **PASS** (All 25 protected baseline files match exact SHA-256 hashes).
   - Anti-hardcoding audit: **PASS** (Zero question equality shortcuts).
   - Network URL audit: **PASS** (`127.0.0.1` enforced everywhere).
2. **Git Working Tree Status**:
   `git status` verified that no source code files in `app/`, `config/`, `models/`, or `evaluation/` were modified.

