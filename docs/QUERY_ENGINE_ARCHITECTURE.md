# AMIPO — Query Engine Architecture Specification

**Architecture Version**: 2.4.0-Production  
**Date**: 2026-11-06  
**Audited Commit**: `3bd933d`  
**Security Level**: Read-Only Deterministic Execution  

---

## 1. Architectural Overview

AMIPO's Query Engine is engineered to solve natural language queries over hybrid institutional records with high precision, provable determinism, and zero arbitrary SQL code injection.

The architecture strictly decouples intent understanding, relational shape compilation, parameterized template execution, and deterministic response composition.

```mermaid
flowchart TD
    UserQuery["User Natural Language Query"] --> InputSanitizer["Input Sanitization & Normalization"]
    InputSanitizer --> ConvRouter["Conversational Front-Layer & Follow-Up Resolver"]
    ConvRouter --> EntityResolver["Fuzzy Entity Resolution & Slot Extraction"]
    EntityResolver --> IntentClassifier["Query Classifier (Rule-Based + Semantic Fallback)"]
    
    IntentClassifier -->|DATABASE_QUERY| QuerySpecCompiler["QuerySpec Relational Shape Compiler"]
    IntentClassifier -->|DOCUMENT_QUERY| RAGRetriever["Hybrid RAG Retrieval Engine"]
    IntentClassifier -->|HYBRID_QUERY| HybridCoordinator["Hybrid Coordinator (SQL + RAG)"]
    IntentClassifier -->|UNSUPPORTED_QUERY| RefusalEngine["Deterministic Refusal Engine"]
    
    QuerySpecCompiler --> ParameterizedTemplates["Parameterized SQL Templates (Template Registry)"]
    ParameterizedTemplates --> CanonicalViews["Canonical Database Views (v_students, v_attendance, etc.)"]
    CanonicalViews --> SQLiteDB[("SQLite Read-Only Engine (institution.db)")]
    
    SQLiteDB --> QueryResultObj["Structured QueryResult Object"]
    QueryResultObj --> FastPathComposer["Deterministic Answer Composer (< 1 ms)"]
    FastPathComposer --> GroundingValidator["Grounding & Citation Validator"]
    GroundingValidator --> AuditLog["Audit Logger (runtime_query_log)"]
    AuditLog --> FinalResponse["Structured AskResponse Output"]
```

---

## 2. Core Subsystems

### 2.1 Entity Resolution Subsystem (`app/core/entities.py`)
- **Canonical Vocabulary**: Indexes 1,112 active students, 4 recruiting companies, 8 job roles, 9 academic departments, 27 technical skills, and 15 course subjects.
- **Normalization Engine**:
  - Automatically maps colloquial and numeric formats (e.g., `student 101`, `stu #005`) into canonical identifiers (`STU101`, `STU005`).
  - Resolves departmental aliases (`CSE` $\rightarrow$ `Computer Science and Engineering`, `Mech` $\rightarrow$ `Mechanical Engineering`).
- **Banned Token Filter**: Explicitly blocks structural database words (`database`, `table`, `system`, `schema`) from polluting entity slot extraction.
- **Resolution States**: Returns strict `ResolutionStatus` (`RESOLVED`, `AMBIGUOUS`, `NOT_FOUND`), preventing ambiguous or missing entities from causing SQL runtime errors.

### 2.2 Intent Classification & Router Subsystem (`app/core/router.py`)
- **Tri-Tier Routing Pipeline**:
  1. *Deterministic Regex & Keyword Rules*: Ultra-fast pattern matching for explicit relational shapes (counts, aggregations, ranges, thresholds, top-N).
  2. *Entity Slot-Based Rules*: Checks for presence of student IDs, company names, course codes, and academic metrics.
  3. *Semantic Fallback*: SentenceTransformer embedding similarity (`all-MiniLM-L6-v2`) against pre-computed capability centroids when queries lack keyword triggers.
- **Slot Extraction Pipeline**:
  - Extracts numeric CGPA and attendance percentage thresholds.
  - Strictly preserves comparison operators (`<`, `<=`, `>`, `>=`).
  - Differentiates subject codes (`CS101`, `MA201`) from general academic inquiries.

### 2.3 QuerySpec Relational Compiler (`app/core/query_spec.py`)
- **Shape-Driven Compilation**: Maps natural language expressions into canonical relational operation shapes:
  - `AggregationQuerySpec`: Total counts, group-by distributions, minimum, maximum, average.
  - `FilterQuerySpec`: Exact threshold filters, multi-criteria conjunctions (`AND`), range checks.
  - `RankingQuerySpec`: Top-N ordering by academic merit.
  - `EntityComparisonSpec`: Side-by-side metric comparison between two students or cohorts.
- **Canonical View Mapping**:
  - `student` / `students` / `department` $\rightarrow$ `v_students`
  - `attendance` $\rightarrow$ `v_attendance`
  - `grade` / `grades` / `marks` $\rightarrow$ `v_grades`
  - `skills` $\rightarrow$ `v_student_skills`
  - `company` / `companies` $\rightarrow$ `v_companies`
  - `schedule` / `timetable` / `course` $\rightarrow$ `v_schedules`
  - `admitted` / `admission` / `quota` $\rightarrow$ `v_admitted_students`

### 2.4 Parameterized Template Registry (`app/database/query_templates.py`)
- **100% Parameterization**: All SQL queries execute strictly through whitelisted parameterized templates. Zero raw SQL construction from user input.
- **Zero Fallthrough Guarantee**: Queries are validated against known schemas prior to execution. Missing records return structured empty sets with canonical citation metadata.
- **Key Production Templates**:
  - `students_by_attendance_threshold`: Supports course-level filtering and student-level deduplication.
  - `students_by_cgpa_threshold`: Strict relational boundary filtering (`>`, `<`, `>=`, `<=`).
  - `students_by_multi_criteria`: Joins academic and attendance views with simultaneous metric evaluation.
  - `company_cgpa_requirements`: Company recruitment criteria retrieval.
  - `company_eligibility_check`: Integrates CriteriaEngine for individual student verification.
  - `count_total`: Authoritative institutional census breakdown.

---

## 3. Canonical Database Views Schema

To protect raw physical tables and ensure stable analytical contracts, all template queries execute against canonical SQL views:

```sql
-- 1. Students Canonical View
CREATE VIEW v_students AS
SELECT student_id, name, department, semester, cgpa, email
FROM students;

-- 2. Attendance Canonical View
CREATE VIEW v_attendance AS
SELECT student_id, course_code, attendance_percentage, classes_held, classes_attended
FROM attendance;

-- 3. Grades Canonical View
CREATE VIEW v_grades AS
SELECT student_id, course_code, course_name, credits, grade, semester
FROM grades;

-- 4. Student Skills Canonical View
CREATE VIEW v_student_skills AS
SELECT student_id, skill
FROM student_skills;

-- 5. Companies Canonical View
CREATE VIEW v_companies AS
SELECT company_id, name, min_cgpa, role, package_lpa, eligible_departments
FROM companies;

-- 6. Schedules Canonical View
CREATE VIEW v_schedules AS
SELECT course_code, course_name, department, semester, day_of_week, start_time, end_time, room
FROM schedules;

-- 7. Admitted Students Canonical View
CREATE VIEW v_admitted_students AS
SELECT application_number, registration_number, name, branch, quota, admission_date, cutoff_marks
FROM admitted_students;
```

---

## 4. Deterministic Answer Composer (`app/core/composer.py`)

- **Sub-Millisecond Rendering**: For all pure `DATABASE_QUERY` results, the response is composed deterministically by Python template formatters in $< 1.0\text{ ms}$, bypassing the LLM completely.
- **Automated Evidence Tagging**: Every fact, count, percentage, and list item is accompanied by an in-line bracketed source citation (`[db:v_students:STU001]`, `[db:v_attendance:STU005]`, `[db:v_companies:COMP001]`).
- **Institutional Context & Caveats**:
  - Roster outputs automatically state the evaluation boundary (e.g., academic threshold vs. company-specific skill checks).
  - Not-found entities return unambiguous status messages indicating active ID ranges.

---

## 5. Security and Concurrency Model

- **Read-Only SQLite Enforcement**:
  - Connected via `sqlite3.connect("file:institution.db?mode=ro", uri=True)`.
  - PRAGMA `query_only = ON` enforced at connection initialization.
  - Mutation attempts (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `REPLACE`) are intercepted before database execution.
- **Thread Safety**: Read-only connections are isolated per request thread with WAL (Write-Ahead Logging) compatibility.

