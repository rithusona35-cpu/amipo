# Institutional Data Dictionary & Canonical Schema Specification
**Document**: PS7 Institutional Database & Data Layer Specification  
**Canonical Database Path**: `data/database/institution.db` (SQLite 3, WAL Mode, Read-Only URI Support)  
**Verification Date**: 2026-11-20 | **Status**: Verified & Audited (100% Pass)  
**Air-Gap Guarantee**: 100% Offline, Zero Cloud Dependencies, Zero Data Mutation in Production

---

## 1. Executive Data Layer Overview & Provenance Notice

This document provides the authoritative, complete specification for all relational database tables, views, constraints, and institutional policy documents of the **PS7 Local Database Question-Answering System**.

### Strict Data Provenance Rules:
1. **Official AMYPO Baseline Datasets**:
   - The primary datasets (`students`, `attendance`, `grades`, `student_skills`, `companies`, `schedules`, `admitted_students`) are derived directly from the official AMYPO CSV files and nominal rolls.
   - **Never Overwritten**: The original CSV files in `data/database/` and policy documents in `data/provided/` are immutable and preserved with cryptographic integrity.
2. **Supplementary Placement Datasets (`supp_*`)**:
   - Placement concepts not present in the original baseline CSVs (such as external coding challenge ratings, multi-tier skill proficiencies, continuous module scores, and placement cell communication rubrics) are housed in explicitly prefixed `supp_*` tables.
   - **No Invented Facts**: Synthetic sample rows in `supp_*` tables are strictly designated as supplementary and are accessed exclusively through canonical `v_*` views.
3. **Canonical Views (`v_*`)**:
   - All query templates, retrieval components, and NL-to-SQL fallback mechanisms interact strictly through canonical `v_*` views, ensuring privacy isolation, PII sanitization, and schema stability.
4. **Read-Only Enforcement**:
   - Production database connections enforce `file:institution.db?mode=ro` and `PRAGMA query_only = ON`, guaranteeing zero database mutations during query processing.

---

## 2. Baseline Relational Tables (7 Required + Auxiliary)

### 2.1 `students` (Required Baseline Table)
- **Table Purpose**: Core academic registry for enrolled students.
- **Underlying File**: `data/database/students.csv` (16 rows)
- **Schema Definition**:
  ```sql
  CREATE TABLE IF NOT EXISTS students (
      student_id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      department TEXT NOT NULL,
      semester INTEGER NOT NULL,
      cgpa REAL NOT NULL CHECK(cgpa >= 0.0 AND cgpa <= 10.0),
      email TEXT UNIQUE NOT NULL
  );
  ```
- **Columns**:
  - `student_id` (`TEXT`, PK): Unique institutional student identifier (e.g. `STU001`).
  - `name` (`TEXT`, NOT NULL): Full legal name of the student.
  - `department` (`TEXT`, NOT NULL): Academic department (e.g. `Computer Science`, `Information Technology`, `Electronics`, `Mechanical`).
  - `semester` (`INTEGER`, NOT NULL): Current academic semester (`1` through `8`).
  - `cgpa` (`REAL`, NOT NULL): Cumulative Grade Point Average on a 10.0 scale. Enforced by `CHECK(cgpa >= 0.0 AND cgpa <= 10.0)`.
  - `email` (`TEXT`, UNIQUE, NOT NULL): Official institutional email address.
- **Constraints**: PK uniqueness verified (0 duplicates), zero null values in non-null columns.

---

### 2.2 `attendance` (Required Baseline Table)
- **Table Purpose**: Course-level lecture attendance tracking.
- **Underlying File**: `data/database/attendance.csv` (22 rows)
- **Schema Definition**:
  ```sql
  CREATE TABLE IF NOT EXISTS attendance (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      student_id TEXT NOT NULL,
      course_code TEXT NOT NULL,
      total_classes INTEGER NOT NULL CHECK(total_classes >= 0),
      attended_classes INTEGER NOT NULL CHECK(attended_classes >= 0),
      attendance_percentage REAL NOT NULL CHECK(attendance_percentage >= 0.0 AND attendance_percentage <= 100.0),
      FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
  );
  ```
- **Columns**:
  - `id` (`INTEGER`, PK AUTOINCREMENT): Unique attendance record ID.
  - `student_id` (`TEXT`, FK): Student identifier referencing `students(student_id)`.
  - `course_code` (`TEXT`, NOT NULL): Subject/course code (e.g. `CS301`, `CS302`).
  - `total_classes` (`INTEGER`, NOT NULL): Total lecture hours conducted (`>= 0`).
  - `attended_classes` (`INTEGER`, NOT NULL): Hours attended by student (`>= 0`).
  - `attendance_percentage` (`REAL`, NOT NULL): Calculated percentage (`0.0` to `100.0`).
- **Constraints**: Foreign key constraint with `ON DELETE CASCADE`. Zero FK violations in production.

---

### 2.3 `grades` (Required Baseline Table)
- **Table Purpose**: Semester-wise subject performance and letter grade records.
- **Underlying File**: `data/database/grades.csv` (21 rows)
- **Schema Definition**:
  ```sql
  CREATE TABLE IF NOT EXISTS grades (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      student_id TEXT NOT NULL,
      course_code TEXT NOT NULL,
      course_name TEXT NOT NULL,
      credits INTEGER NOT NULL CHECK(credits > 0),
      grade TEXT NOT NULL,
      semester INTEGER NOT NULL,
      FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
  );
  ```
- **Columns**:
  - `id` (`INTEGER`, PK AUTOINCREMENT): Unique grade record ID.
  - `student_id` (`TEXT`, FK): Student identifier referencing `students(student_id)`.
  - `course_code` (`TEXT`, NOT NULL): Course catalog code (e.g. `CS301`, `IT301`).
  - `course_name` (`TEXT`, NOT NULL): Full academic title of the subject.
  - `credits` (`INTEGER`, NOT NULL): Subject credit weight (`> 0`).
  - `grade` (`TEXT`, NOT NULL): Assigned letter grade (`A+`, `A`, `B+`, `B`, `C+`, `C`, `F`).
  - `semester` (`INTEGER`, NOT NULL): Semester during which the course was taken.
- **Constraints**: Foreign key constraint with `ON DELETE CASCADE`. Zero orphans.

---

### 2.4 `student_skills` (Required Baseline Table)
- **Table Purpose**: Technical and tool proficiencies reported for students.
- **Underlying File**: `data/database/student_skills.csv` (35 rows)
- **Schema Definition**:
  ```sql
  CREATE TABLE IF NOT EXISTS student_skills (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      student_id TEXT NOT NULL,
      skill TEXT NOT NULL,
      FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
  );
  ```
- **Columns**:
  - `id` (`INTEGER`, PK AUTOINCREMENT): Unique skill mapping ID.
  - `student_id` (`TEXT`, FK): Student identifier referencing `students(student_id)`.
  - `skill` (`TEXT`, NOT NULL): Normalized technology or programming language name (e.g. `Python`, `SQL`, `Docker`, `Machine Learning`).
- **Constraints**: Foreign key constraint with `ON DELETE CASCADE`.

---

### 2.5 `companies` (Required Baseline Table)
- **Table Purpose**: Corporate recruitment drives and baseline eligibility criteria.
- **Underlying File**: `data/database/companies.csv` (4 rows)
- **Schema Definition**:
  ```sql
  CREATE TABLE IF NOT EXISTS companies (
      company_id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      min_cgpa REAL NOT NULL CHECK(min_cgpa >= 0.0 AND min_cgpa <= 10.0),
      eligible_departments TEXT NOT NULL,
      role TEXT NOT NULL,
      package_lpa REAL NOT NULL CHECK(package_lpa > 0.0)
  );
  ```
- **Columns**:
  - `company_id` (`TEXT`, PK): Unique recruitment entity code (e.g. `COMP001`).
  - `name` (`TEXT`, NOT NULL): Corporate employer name (e.g. `TechNova Systems`, `QuantFin Analytics`).
  - `min_cgpa` (`REAL`, NOT NULL): Minimum cutoff CGPA (`CHECK(min_cgpa >= 0.0 AND min_cgpa <= 10.0)`).
  - `eligible_departments` (`TEXT`, NOT NULL): Semicolon-delimited list of eligible branches.
  - `role` (`TEXT`, NOT NULL): Job role/profile (e.g. `Software Development Engineer`).
  - `package_lpa` (`REAL`, NOT NULL): Annual compensation in Lakhs Per Annum (`CHECK(package_lpa > 0.0)`).
- **All 4 Baseline Company Records**:
  | company_id | name | min_cgpa | eligible_departments | role | package_lpa |
  | :--- | :--- | :---: | :--- | :--- | :---: |
  | `COMP001` | TechNova Systems | 8.5 | Computer Science;Information Technology | Software Development Engineer | 18.5 |
  | `COMP002` | QuantFin Analytics | 8.0 | Computer Science;Information Technology;Electronics | Data Engineer | 15.0 |
  | `COMP003` | Apex Innovations | 7.0 | Computer Science;Information Technology;Electronics;Mechanical | Systems Associate | 8.5 |
  | `COMP004` | CoreMech Dynamics | 6.5 | Mechanical;Electronics | Graduate Engineer Trainee | 6.5 |

---

### 2.6 `schedules` (Required Baseline Table)
- **Table Purpose**: Class timetables, instructional venues, and faculty assignments.
- **Underlying File**: `data/database/schedules.csv` (24 rows)
- **Schema Definition**:
  ```sql
  CREATE TABLE IF NOT EXISTS schedules (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      course_code TEXT NOT NULL,
      course_name TEXT NOT NULL,
      department TEXT NOT NULL DEFAULT 'General',
      day_of_week TEXT NOT NULL,
      start_time TEXT NOT NULL DEFAULT '09:00',
      end_time TEXT NOT NULL DEFAULT '10:30',
      time_slot TEXT NOT NULL,
      room TEXT NOT NULL,
      instructor TEXT NOT NULL
  );
  ```
- **Columns**:
  - `id` (`INTEGER`, PK AUTOINCREMENT): Unique schedule item ID.
  - `course_code` (`TEXT`, NOT NULL): Subject code.
  - `course_name` (`TEXT`, NOT NULL): Course title.
  - `department` (`TEXT`, NOT NULL): Department offering the course.
  - `day_of_week` (`TEXT`, NOT NULL): Day (`Monday` through `Friday`).
  - `start_time` (`TEXT`, NOT NULL): Class commencement time (`HH:MM`).
  - `end_time` (`TEXT`, NOT NULL): Class conclusion time (`HH:MM`).
  - `time_slot` (`TEXT`, NOT NULL): Time interval string.
  - `room` (`TEXT`, NOT NULL): Classroom, laboratory, or seminar hall venue.
  - `instructor` (`TEXT`, NOT NULL): Faculty member in charge.

---

### 2.7 `query_log` (Required Baseline Table)
- **Table Purpose**: System audit trail capturing queries, classifications, generated SQL, citations, and confidence scores.
- **Current Production Rows**: 30,543 rows
- **Schema Definition**:
  ```sql
  CREATE TABLE IF NOT EXISTS query_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
      request_id TEXT NOT NULL,
      user_id TEXT,
      role TEXT DEFAULT 'guest',
      access_status TEXT DEFAULT 'allowed',
      question TEXT NOT NULL,
      effective_question TEXT,
      query_type TEXT NOT NULL,
      sql_executed TEXT,
      retrieved_doc_ids TEXT,
      answer TEXT NOT NULL,
      confidence REAL NOT NULL CHECK(confidence >= 0.0 AND confidence <= 1.0)
  );
  ```
- **Columns**:
  - `id` (`INTEGER`, PK AUTOINCREMENT): Auto-incrementing log entry ID.
  - `timestamp` (`DATETIME`): UTC ISO timestamp of query execution.
  - `request_id` (`TEXT`, NOT NULL): Unique UUID request correlation token.
  - `user_id` (`TEXT`): User handle making the request.
  - `role` (`TEXT`): Persona role (`student`, `staff`, `admin`, `guest`).
  - `access_status` (`TEXT`): Access control decision (`allowed`, `denied`).
  - `question` (`TEXT`, NOT NULL): Verbatim user inquiry text.
  - `effective_question` (`TEXT`): Query text following pronoun resolution or entity rewriting.
  - `query_type` (`TEXT`, NOT NULL): Classification (`DATABASE_QUERY`, `DOCUMENT_QUERY`, `HYBRID_QUERY`, `UNSUPPORTED_QUERY`).
  - `sql_executed` (`TEXT`): Parameterized SQL query executed (if applicable).
  - `retrieved_doc_ids` (`TEXT`): Comma-delimited list of cited chunk IDs.
  - `answer` (`TEXT`, NOT NULL): Final synthesized answer with bracketed citations.
  - `confidence` (`REAL`, NOT NULL): Explainable confidence metric (`0.0` to `1.0`).

---

### 2.8 Auxiliary Baseline Tables

#### `admitted_students` (1,096 rows)
- **Source**: `data/database/admitted_students_nominal_roll_2026_2027.csv`
- **Columns (34)**: `id`, `student_id` (UNIQUE), `sl_no`, `admission_number`, `application_no`, `date_of_admn`, `branch`, `department`, `year`, `seat_type`, `sec`, `registration_number`, `student_name`, `gender`, `dob`, `aadhaar_no`, `father_name`, `mother_name`, `district`, `state`, `blood_group`, `community`, `school_studied`, `email`, `hosteller_day_scholar`, `cutoff`, `allotted_category`, `first_graduate`, `file_dues`, `semester`, `cgpa`, `attendance_percentage`, `technical_skills`, `placement_eligibility_status`.

#### `users` (9 rows)
- **Purpose**: Multi-persona role-based access control authentication mapping.
- **Columns (5)**: `user_id` (PK), `name`, `role` (`student`, `staff`, `admin`), `student_id` (FK -> `students`), `email`.
- **Pre-Configured Personas**:
  - `admin_user` / `DIR001`: Institutional Director / Dean (Full Admin Privileges).
  - `staff_user` / `staff_dean`: Faculty / Placement Evaluator (Institutional Records Access).
  - `student_aarav` (`STU001`): Aarav Sharma (Computer Science, Sem 6, CGPA 9.4).
  - `student_diya` (`STU002`): Diya Patel (Information Technology, Sem 6, CGPA 8.7).
  - `student_rohan` (`STU003`): Rohan Iyer (Computer Science, Sem 4, CGPA 7.8).
  - `student_kavya` (`STU004`): Kavya Nair (Computer Science, Sem 6, CGPA 9.1).
  - `student_vikram` (`STU005`): Vikram Singh (Mechanical, Sem 6, CGPA 8.2).

#### `feedback` (130 rows)
- **Purpose**: User thumbs up/down satisfaction ratings and comments from Streamlit UI.
- **Columns (8)**: `id` (PK), `timestamp`, `request_id`, `user_id`, `question`, `answer`, `rating` (`-1` or `1`), `comment`.

#### `company_criteria` (25 rows)
- **Purpose**: Fine-grained corporate recruitment rule catalog (CGPA cutoffs, standing arrears policies, department restrictions).

#### `runtime_query_log` (36,427 rows)
- **Purpose**: High-throughput telemetry capturing routing latency and execution outcomes.

#### `imported_nominal_roll` & `excel_import_audit` (0 rows)
- **Purpose**: Dynamic administrative staging tables for Excel workbook imports (`.xlsx` multi-sheet ingestion via `app/ingestion/excel_importer.py`). Staging tables remain empty until an administrative workbook upload occurs.

---

## 3. Canonical Database Views Specification (`v_*`)

All analytical queries, matching engines, and guarded NL-to-SQL fallbacks access institutional data strictly via canonical views.

| # | Canonical View | Underlying Base Table | Data Provenance | Purpose / Privacy Safeguard |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `v_students` | `students` | AMYPO Baseline | Exposes student academic standing; omits internal administrative flags. |
| 2 | `v_attendance` | `attendance` | AMYPO Baseline | Sanitizes percentage strings; outputs rounded numerical values. |
| 3 | `v_grades` | `grades` | AMYPO Baseline | Subject marks and letter grades. |
| 4 | `v_student_skills` | `student_skills` | AMYPO Baseline | Technical and tool proficiency mappings. |
| 5 | `v_companies` | `companies` | AMYPO Baseline | Recruitment criteria, min CGPA, packages, and eligible departments. |
| 6 | `v_schedules` | `schedules` | AMYPO Baseline | Course schedules, classrooms, and faculty instructor assignments. |
| 7 | `v_admitted_students` | `admitted_students` | AMYPO Baseline | First-year admissions roster; **strictly omits sensitive PII** (Aadhaar, DOB, parents' contact details). |
| 8 | `v_company_criteria` | `company_criteria` + `companies` | AMYPO Baseline | Unified recruitment rule engine view combining corporate criteria. |
| 9 | `v_student_summary` | `students` + `attendance` + `grades` | AMYPO Baseline | Consolidated analytical view summarizing CGPA, average attendance, and earned credits. |
| 10| `v_course_completion` | `supp_course_completions` | Supplementary | Degree course completion records and graduation eligibility. |
| 11| `v_module_scores` | `supp_module_scores` | Supplementary | Continuous modular evaluation and laboratory training assessment metrics. |
| 12| `v_project_grades` | `supp_project_grades` | Supplementary | Capstone and semester engineering project evaluations. |
| 13| `v_coding_challenges` | `supp_coding_challenges` | Supplementary | Competitive coding platform ratings (LeetCode, CodeChef, HackerRank). |
| 14| `v_skill_proficiency` | `supp_skill_proficiency` | Supplementary | 4-tier categorical proficiencies (`language`, `framework`, `tool`, `soft`). |
| 15| `v_project_experience` | `supp_project_experience` | Supplementary | Engineering project portfolio descriptions and technology stacks. |
| 16| `v_communication_rating`| `supp_communication_ratings` | Supplementary | Placement cell soft skills evaluation rubrics. |
| 17| `v_module_catalog` | `supp_module_catalog` | Supplementary | Institutional curriculum module catalog for elective and bridge recommendations. |
| 18| `v_imported_nominal_roll`| `imported_nominal_roll` | Administrative | Staging view for imported Excel nominal rolls. |

---

## 4. Supplementary Tables Specification (`supp_*`)

| Table Name | Rows | Columns | Purpose |
| :--- | :---: | :--- | :--- |
| `supp_module_catalog` | 11 | `module_id`, `module_code`, `title`, `description`, `department`, `credits`, `skills_covered`, `duration_hours` | Catalog of elective learning modules for skill-gap bridging. |
| `supp_course_completions` | 16 | `id`, `student_id`, `course_code`, `course_name`, `credits_earned`, `grade`, `completion_status`, `completion_date` | Academic course completions for degree audit. |
| `supp_module_scores` | 14 | `id`, `student_id`, `module_code`, `module_title`, `score`, `max_score`, `percentage`, `assessment_date` | Continuous modular assessment grades. |
| `supp_coding_challenges` | 11 | `id`, `student_id`, `platform`, `handle`, `problems_solved`, `rating`, `percentile`, `rank_tier`, `last_active_date` | Competitive programming metrics. |
| `supp_skill_proficiency` | 39 | `id`, `student_id`, `skill_name`, `skill_type`, `proficiency_level`, `proficiency_score`, `years_experience`, `verified` | Multi-tier skill proficiency records. |
| `supp_project_experience` | 9 | `id`, `student_id`, `project_name`, `domain`, `role`, `duration_weeks`, `technologies_used`, `description`, `github_url` | Practical engineering project portfolio. |
| `supp_project_grades` | 10 | `id`, `student_id`, `project_title`, `project_domain`, `grade`, `score_percentage`, `semester`, `evaluator` | Project evaluation grades. |
| `supp_communication_ratings` | 10 | `id`, `student_id`, `verbal_score`, `written_score`, `presentation_score`, `overall_rating`, `evaluator`, `evaluation_date` | Soft skills assessment scores. |

---

## 5. Institutional Policy Documents Inventory

All institutional policy documents are available in both PDF format and paired UTF-8 plain text in `data/documents/` and `data/provided/`:

| Policy Document | PDF Path | Text Path | Indexed Chunks | Content Summary |
| :--- | :--- | :--- | :---: | :--- |
| **Academic Calendar** | `data/documents/academic_calendar_policy.pdf` | `academic_calendar_policy.txt` | 6 | Term dates, semester examination schedules, add/drop deadlines, and holiday lists. |
| **Attendance Policy** | `data/documents/attendance_policy.pdf` | `attendance_policy.txt` | 6 | 75% minimum mandatory attendance rule, 65–75% medical condonation fees, and detention rules. |
| **Attendance 2024 / 2026**| — | `attendance_policy_2024.txt`<br>`attendance_policy_2026.txt` | 9 | Historical and revised condonation fee comparisons across academic years. |
| **Examination Policy** | `data/documents/exam_policy.pdf` | `exam_policy.txt` | 5 | Continuous internal evaluation weighting (40%), end-semester exam (60%), re-evaluation rules. |
| **Hostel Policy & FAQs** | `data/documents/hostel_policy.pdf` | `hostel_faq.txt` | 8 | Room allocation rules, curfew timings (8:30 PM), mess fees, visitor regulations, and warden contacts. |
| **Placement Policy** | `data/documents/placement_policy.pdf` | `placement_policy.txt` | 5 | Campus placement eligibility, one-student-one-job policy, dream offer criteria, and code of conduct. |
| **Fee Structure 2026** | — | `fee_structure_2026.txt` | 5 | Tuition fee breakdown, lab fees, hostel deposits, and late payment penalties. |
| **Policy Exceptions** | — | `policy_with_exceptions.txt` | 4 | Dean-level discretionary exemptions for medical emergencies and athletic representations. |
| **Circulars & Advisories**| `data/documents/scanned_circular.pdf` | `split_clause_policy.txt`<br>`query_log_advisory.txt` | 9 | Administrative circulars on library dues and campus disciplinary regulations. |

---

## 6. Data Integrity & Verification Audit Results

A rigorous database audit was executed against `data/database/institution.db`:

1. **Database File Integrity (`PRAGMA integrity_check`)**:
   - Result: `ok` (Zero database corruption or b-tree faults).
2. **Foreign Key Integrity (`PRAGMA foreign_key_check`)**:
   - Result: `0 violations` (Zero orphaned rows across child tables `attendance`, `grades`, `student_skills`, `users`).
3. **Primary Key Uniqueness**:
   - Result: `0 duplicates` (Verified across all 22 relational tables).
4. **Data Type and Check Constraints**:
   - Student CGPA: $100\%$ within $[0.0, 10.0]$ range.
   - Attendance percentage: $100\%$ within $[0.0, 100.0]$ range.
   - Company package: $100\% > 0.0\text{ LPA}$.
5. **CSV-to-SQLite Ingestion Invariant**:
   - Verified clean-room rebuild from `data/database/*.csv` matches canonical row counts exactly:
     - `students`: 16 rows
     - `attendance`: 22 rows
     - `grades`: 21 rows
     - `student_skills`: 35 rows
     - `companies`: 4 rows
     - `schedules`: 24 rows
     - `admitted_students`: 1,096 rows
6. **Immutability Enforcement**:
   - Verified that `get_readonly_db_connection()` raises `sqlite3.OperationalError: attempt to write a readonly database` on any attempted write operation (`INSERT`, `UPDATE`, `DELETE`, `CREATE`, `DROP`).

---

## 7. Verification Commands

To verify the database layer and all data dictionary specifications independently, run:

```powershell
# 1. Execute complete database unit and integration test suite
python -m pytest tests/test_database.py -v

# 2. Verify foreign key integrity
python -c "import sqlite3; conn = sqlite3.connect('data/database/institution.db'); print('FK violations:', conn.execute('PRAGMA foreign_key_check;').fetchall())"

# 3. Verify database integrity
python -c "import sqlite3; conn = sqlite3.connect('data/database/institution.db'); print('Integrity:', conn.execute('PRAGMA integrity_check;').fetchall())"

# 4. Verify canonical views execution
python -c "import sqlite3; conn = sqlite3.connect('data/database/institution.db'); [print(v[0], conn.execute(f'SELECT COUNT(*) FROM {v[0]}').fetchone()[0]) for v in conn.execute(\"SELECT name FROM sqlite_master WHERE type='view'\").fetchall()]"
```
