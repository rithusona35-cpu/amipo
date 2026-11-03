# Placement Data Dictionary & Canonical Schema Specification (STEP PLACEMENT-DATA)

> **Data Integrity and Provenance Notice**:
> This document distinguishes official AMYPO baseline data from supplementary (`supp_*`) data.
> Any placement concept not provided in the original AMYPO CSV files has been placed in an explicitly
> prefixed `supp_*` table with realistic synthetic sample rows. **Nothing in `supp_*` tables is presented as official AMYPO data.**
> All matching engines, NL-to-SQL fallbacks, and retrieval components access these datasets strictly through canonical `v_*` views.

---

## 1. Canonical Views Mapping Summary

The table below outlines the 10 core placement concepts required by the matching engine and their mapping to canonical database views and underlying storage tables.

| # | Placement Concept | Canonical View | Underlying Base Table | Data Provenance | Status / Description |
|---|---|---|---|---|---|
| 1 | Course Completion | `v_course_completion` | `supp_course_completions` | **Supplementary (`supp_`)** | Degree requirement and course completion tracking with letter grades and completion dates. |
| 2 | Module Scores | `v_module_scores` | `supp_module_scores` | **Supplementary (`supp_`)** | Continuous modular evaluation scores and laboratory performance out of 100%. |
| 3 | Project Grades | `v_project_grades` | `supp_project_grades` | **Supplementary (`supp_`)** | Capstone and semester project grades, domains, scores, and faculty evaluators. |
| 4 | Coding Challenge Performance | `v_coding_challenges` | `supp_coding_challenges` | **Supplementary (`supp_`)** | Competitive programming metrics (LeetCode, CodeChef, HackerRank) with ratings and percentiles. |
| 5 | Attendance | `v_attendance` | `attendance` | **AMYPO Baseline** | Course-wise lecture attendance, conducted/attended hours, and attendance percentage. |
| 6 | Skill Proficiency | `v_skill_proficiency` | `supp_skill_proficiency` | **Supplementary (`supp_`)** | Categorized competencies (`language`, `framework`, `tool`, `soft`) with 1–4 ordinal proficiency levels. |
| 7 | Project Experience | `v_project_experience` | `supp_project_experience` | **Supplementary (`supp_`)** | Detailed project portfolio descriptions, student roles, duration, and GitHub repositories. |
| 8 | Communication Rating | `v_communication_rating` | `supp_communication_ratings` | **Supplementary (`supp_`)** | Placement cell soft skills evaluation rubrics (verbal, written, presentation, composite). |
| 9 | Company and Role Criteria | `v_company_criteria` | `companies` + `company_criteria` | **AMYPO Baseline** | Recruitment eligibility rules (CGPA, departments, active arrears, required skills). |
| 10 | Module Catalog | `v_module_catalog` | `supp_module_catalog` | **Supplementary (`supp_`)** | Institutional curriculum and bridge module catalog with learning outcomes and covered skills. |

---

## 2. Canonical Views Specification

### 2.1 `v_course_completion`
- **View Purpose**: Provides verified academic course completion records for graduation and placement eligibility checks.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_course_completion AS
  SELECT 
      id,
      student_id,
      course_code,
      course_name,
      credits_earned,
      grade,
      completion_status,
      completion_date
  FROM supp_course_completions;
  ```
- **Columns**:
  - `id` (INTEGER, PK): Unique record identifier.
  - `student_id` (TEXT, FK): Student identifier referencing `v_students.student_id`.
  - `course_code` (TEXT): Course code (e.g. `CS101`, `CS201`, `IT301`).
  - `course_name` (TEXT): Full academic title of the course.
  - `credits_earned` (INTEGER): Academic credits credited to student.
  - `grade` (TEXT): Letter grade (`S`, `A`, `B`, `C`, `D`, `E`, `U`).
  - `completion_status` (TEXT): Status enum (`'Completed'`, `'In Progress'`, `'Dropped'`, `'Exempted'`).
  - `completion_date` (TEXT): Completion date in ISO format (`YYYY-MM-DD`).

### 2.2 `v_module_scores`
- **View Purpose**: Exposes continuous modular evaluation scores and laboratory training assessment metrics.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_module_scores AS
  SELECT 
      id,
      student_id,
      module_code,
      module_title,
      score,
      max_score,
      percentage,
      assessment_date
  FROM supp_module_scores;
  ```
- **Columns**:
  - `id` (INTEGER, PK): Unique evaluation record identifier.
  - `student_id` (TEXT, FK): Student identifier.
  - `module_code` (TEXT, FK): Module code referencing `v_module_catalog.module_code`.
  - `module_title` (TEXT): Module title.
  - `score` (REAL): Attained numerical score.
  - `max_score` (REAL): Maximum attainable score (default `100.0`).
  - `percentage` (REAL): Score percentage (`0.0` to `100.0`).
  - `assessment_date` (TEXT): Assessment date (`YYYY-MM-DD`).

### 2.3 `v_project_grades`
- **View Purpose**: Supplies academic and capstone project performance evaluations.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_project_grades AS
  SELECT 
      id,
      student_id,
      project_title,
      project_domain,
      grade,
      score_percentage,
      semester,
      evaluator
  FROM supp_project_grades;
  ```
- **Columns**:
  - `id` (INTEGER, PK): Unique project evaluation record identifier.
  - `student_id` (TEXT, FK): Student identifier.
  - `project_title` (TEXT): Project title.
  - `project_domain` (TEXT): Technical specialization domain (e.g., `Cloud / Systems`, `Computer Vision`).
  - `grade` (TEXT): Assigned letter grade.
  - `score_percentage` (REAL): Continuous assessment percentage score.
  - `semester` (INTEGER): Semester standing when project was evaluated (`1` to `8`).
  - `evaluator` (TEXT): Evaluating faculty member or panel chair.

### 2.4 `v_coding_challenges`
- **View Purpose**: Competitive programming benchmarks across external coding platforms.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_coding_challenges AS
  SELECT 
      id,
      student_id,
      platform,
      handle,
      problems_solved,
      rating,
      percentile,
      rank_tier,
      last_active_date
  FROM supp_coding_challenges;
  ```
- **Columns**:
  - `id` (INTEGER, PK): Unique record identifier.
  - `student_id` (TEXT, FK): Student identifier.
  - `platform` (TEXT): Platform name (`LeetCode`, `CodeChef`, `HackerRank`).
  - `handle` (TEXT): Verified user handle.
  - `problems_solved` (INTEGER): Total count of solved algorithmic problems.
  - `rating` (INTEGER): Elo or contest skill rating.
  - `percentile` (REAL): Global percentile rank (`0.0` to `100.0`).
  - `rank_tier` (TEXT): Badge or tier classification (`Guardian`, `Knight`, `Gold`, `Silver`).
  - `last_active_date` (TEXT): Date of last active submission.

### 2.5 `v_attendance` (AMYPO Baseline)
- **View Purpose**: Official institutional class attendance metrics.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_attendance AS
  SELECT 
      id,
      student_id,
      course_code,
      total_classes,
      attended_classes,
      ROUND(CAST(REPLACE(REPLACE(attendance_percentage, '%', ''), ',', '') AS REAL), 1) AS attendance_percentage
  FROM attendance;
  ```

### 2.6 `v_skill_proficiency`
- **View Purpose**: Structured technical and soft skill inventory classified into canonical types (`language`, `framework`, `tool`, `soft`) with 1–4 ordinal proficiency levels.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_skill_proficiency AS
  SELECT 
      id,
      student_id,
      skill_name,
      skill_type,
      proficiency_level,
      proficiency_score,
      years_experience,
      verified
  FROM supp_skill_proficiency;
  ```
- **Columns**:
  - `id` (INTEGER, PK): Unique skill proficiency identifier.
  - `student_id` (TEXT, FK): Student identifier.
  - `skill_name` (TEXT): Canonical skill name (normalized via `app.core.skills`).
  - `skill_type` (TEXT): Canonical category enum:
    - `'language'`: Programming and query languages (e.g., Python, JavaScript, C++, SQL).
    - `'framework'`: Software frameworks and libraries (e.g., React, Spring Boot, PyTorch, Node.js).
    - `'tool'`: Infrastructure, databases, and DevOps tools (e.g., Docker, Kubernetes, PostgreSQL, AWS).
    - `'soft'`: Interpersonal and communication competencies (e.g., Communication, Presentation, Leadership).
  - `proficiency_level` (TEXT): Ordinal level (`'Beginner'`, `'Intermediate'`, `'Advanced'`, `'Expert'`).
  - `proficiency_score` (INTEGER): Numerical rank (`1` = Beginner, `2` = Intermediate, `3` = Advanced, `4` = Expert).
  - `years_experience` (REAL): Practical experience in years.
  - `verified` (INTEGER): Verification flag (`1` if verified, `0` otherwise).

### 2.7 `v_project_experience`
- **View Purpose**: Portfolio of practical software and engineering projects built by students.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_project_experience AS
  SELECT 
      id,
      student_id,
      project_name,
      domain,
      role,
      duration_weeks,
      technologies_used,
      description,
      github_url
  FROM supp_project_experience;
  ```
- **Columns**:
  - `id` (INTEGER, PK): Unique project portfolio record ID.
  - `student_id` (TEXT, FK): Student identifier.
  - `project_name` (TEXT): Title of the project.
  - `domain` (TEXT): Industry domain (e.g., `Fintech`, `Cloud Infrastructure`, `Healthcare AI`).
  - `role` (TEXT): Role executed (e.g., `Lead Developer`, `Backend Engineer`).
  - `duration_weeks` (INTEGER): Project timeframe in weeks.
  - `technologies_used` (TEXT): Comma-separated stack components.
  - `description` (TEXT): Architectural overview and key deliverables.
  - `github_url` (TEXT): Repository URL.

### 2.8 `v_communication_rating`
- **View Purpose**: Placement cell communication evaluations across structured rubrics.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_communication_rating AS
  SELECT 
      id,
      student_id,
      verbal_score,
      written_score,
      presentation_score,
      overall_rating,
      evaluator,
      evaluation_date
  FROM supp_communication_ratings;
  ```
- **Columns**:
  - `id` (INTEGER, PK): Unique record identifier.
  - `student_id` (TEXT, FK): Student identifier.
  - `verbal_score` (REAL): Spoken articulation score (`0.0` to `10.0`).
  - `written_score` (REAL): Technical documentation and email writing score (`0.0` to `10.0`).
  - `presentation_score` (REAL): Slide delivery and audience engagement score (`0.0` to `10.0`).
  - `overall_rating` (REAL): Composite evaluation score (`0.0` to `10.0`).
  - `evaluator` (TEXT): Panel chair or placement trainer.
  - `evaluation_date` (TEXT): Evaluation date (`YYYY-MM-DD`).

### 2.9 `v_company_criteria` (AMYPO Baseline)
- **View Purpose**: Unifies company recruitment drives and explicit recruitment rules into a single rule-engine schema.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_company_criteria AS
  SELECT 
      cc.company_id,
      cc.company_name,
      cc.role,
      cc.field,
      cc.operator,
      cc.value,
      cc.unit,
      cc.rule_type
  FROM company_criteria cc
  UNION ALL
  SELECT 
      c.company_id,
      c.name AS company_name,
      c.role,
      'cgpa' AS field,
      '>=' AS operator,
      CAST(c.min_cgpa AS TEXT) AS value,
      'grade_point' AS unit,
      'required' AS rule_type
  FROM companies c
  WHERE c.min_cgpa IS NOT NULL
  UNION ALL
  SELECT 
      c.company_id,
      c.name AS company_name,
      c.role,
      'department' AS field,
      'in' AS operator,
      c.eligible_departments AS value,
      'text' AS unit,
      'required' AS rule_type
  FROM companies c
  WHERE c.eligible_departments IS NOT NULL
  UNION ALL
  SELECT 
      c.company_id,
      c.name AS company_name,
      c.role,
      'active_arrears' AS field,
      '==' AS operator,
      '0' AS value,
      'count' AS unit,
      'required' AS rule_type
  FROM companies c;
  ```

### 2.10 `v_module_catalog`
- **View Purpose**: Official curriculum module catalog used for elective recommendations and skill-gap bridging.
- **SQL Definition**:
  ```sql
  CREATE VIEW IF NOT EXISTS v_module_catalog AS
  SELECT 
      module_id,
      module_code,
      title,
      description,
      department,
      credits,
      skills_covered,
      duration_hours
  FROM supp_module_catalog;
  ```
- **Columns**:
  - `module_id` (TEXT, PK): Unique internal module ID (e.g., `MOD_CS_01`).
  - `module_code` (TEXT, UNIQUE): Canonical course code (e.g., `CS-MOD-01`).
  - `title` (TEXT): Formal course module title.
  - `description` (TEXT): Syllabus description and prerequisites.
  - `department` (TEXT): Offering academic department (`Computer Science`, `Information Technology`, etc.).
  - `credits` (INTEGER): Credit weighting.
  - `skills_covered` (TEXT): Comma-separated list of covered skills.
  - `duration_hours` (INTEGER): Total classroom and laboratory instructional hours.

---

## 3. Supplementary Tables (`supp_*`) Sample Rows

### 3.1 `supp_module_catalog`
| module_id | module_code | title | department | credits | skills_covered | duration_hours |
|---|---|---|---|---|---|---|
| `MOD_CS_01` | `CS-MOD-01` | Container Fundamentals and Docker | Computer Science | 3 | Docker, Containers, Linux, DevOps | 45 |
| `MOD_CS_02` | `CS-MOD-02` | Cloud Container Orchestration with Kubernetes | Computer Science | 4 | Kubernetes, K8s, Cloud, DevOps, Orchestration | 60 |
| `MOD_CS_03` | `CS-MOD-03` | Modern Web Engineering with React & TypeScript | Computer Science | 3 | React, JavaScript, TypeScript, Frontend, Web | 45 |
| `MOD_CS_04` | `CS-MOD-04` | Advanced Database Systems and PostgreSQL | Computer Science | 3 | PostgreSQL, SQL, Databases, Query Optimization | 45 |
| `MOD_CS_05` | `CS-MOD-05` | Python for Systems Engineering & Machine Learning | Computer Science | 4 | Python, Machine Learning, Data Science, Scripting | 60 |
| `MOD_CS_06` | `CS-MOD-06` | Deep Learning and Neural Architectures | Computer Science | 4 | Deep Learning, PyTorch, Artificial Intelligence, Neural Networks | 60 |
| `MOD_IT_01` | `IT-MOD-01` | Backend Architecture with Node.js and Microservices | Information Technology | 3 | Node.js, JavaScript, Microservices, Backend, Redis | 45 |
| `MOD_IT_02` | `IT-MOD-02` | Cloud Infrastructure on AWS and Terraform | Information Technology | 3 | AWS, Cloud, Terraform, DevOps, Infrastructure | 45 |
| `MOD_EC_01` | `EC-MOD-01` | Embedded Systems and ARM Microcontrollers | Electronics | 3 | C++, Embedded Systems, Microcontrollers, RTOS | 45 |
| `MOD_ME_01` | `ME-MOD-01` | Robotics Automation and CAD/CAM Studio | Mechanical | 3 | Robotics, CAD, Automation, Python, ROS | 45 |
| `MOD_GEN_01`| `GEN-MOD-01`| Professional Communication and Corporate Presentation | General | 2 | Communication, Presentation, Leadership, Soft Skills | 30 |

### 3.2 `supp_course_completions` (Sample)
| id | student_id | course_code | course_name | credits_earned | grade | completion_status | completion_date |
|---|---|---|---|---|---|---|---|
| 1 | `STU001` | `CS101` | Introduction to Computing | 4 | `S` | Completed | 2024-05-15 |
| 2 | `STU001` | `CS201` | Data Structures and Algorithms | 4 | `S` | Completed | 2024-11-20 |
| 3 | `STU001` | `CS301` | Database Management Systems | 4 | `A` | Completed | 2025-05-12 |
| 4 | `STU002` | `CS101` | Introduction to Computing | 4 | `A` | Completed | 2024-05-15 |

### 3.3 `supp_module_scores` (Sample)
| id | student_id | module_code | module_title | score | max_score | percentage | assessment_date |
|---|---|---|---|---|---|---|---|
| 1 | `STU001` | `CS-MOD-01` | Container Fundamentals and Docker | 94.5 | 100.0 | 94.5 | 2025-08-10 |
| 2 | `STU001` | `CS-MOD-02` | Cloud Container Orchestration with Kubernetes | 92.0 | 100.0 | 92.0 | 2025-09-15 |
| 3 | `STU001` | `CS-MOD-05` | Python for Systems Engineering & Machine Learning | 96.0 | 100.0 | 96.0 | 2025-10-05 |
| 4 | `STU002` | `CS-MOD-03` | Modern Web Engineering with React & TypeScript | 88.0 | 100.0 | 88.0 | 2025-08-10 |

### 3.4 `supp_coding_challenges` (Sample)
| id | student_id | platform | handle | problems_solved | rating | percentile | rank_tier | last_active_date |
|---|---|---|---|---|---|---|---|---|
| 1 | `STU001` | `LeetCode` | `aarav_s` | 680 | 2150 | 97.5 | `Guardian` | 2026-02-15 |
| 2 | `STU001` | `CodeChef` | `aarav_s` | 180 | 2020 | 96.0 | `5-Star` | 2026-01-28 |
| 3 | `STU002` | `LeetCode` | `priya_p` | 450 | 1860 | 89.0 | `Knight` | 2026-02-10 |
| 4 | `STU004` | `LeetCode` | `ananya_i` | 620 | 2080 | 95.5 | `Guardian` | 2026-02-18 |

### 3.5 `supp_skill_proficiency` (Sample)
| id | student_id | skill_name | skill_type | proficiency_level | proficiency_score | years_experience | verified |
|---|---|---|---|---|---|---|---|
| 1 | `STU001` | `Python` | `language` | `Expert` | 4 | 3.5 | 1 |
| 2 | `STU001` | `SQL` | `language` | `Advanced` | 3 | 2.5 | 1 |
| 3 | `STU001` | `Machine Learning` | `tool` | `Advanced` | 3 | 2.0 | 1 |
| 4 | `STU001` | `Docker` | `tool` | `Advanced` | 3 | 2.0 | 1 |
| 5 | `STU001` | `Kubernetes` | `tool` | `Intermediate` | 2 | 1.5 | 1 |
| 6 | `STU001` | `Communication` | `soft` | `Advanced` | 3 | 3.0 | 1 |
| 7 | `STU002` | `Java` | `language` | `Advanced` | 3 | 2.5 | 1 |
| 8 | `STU002` | `Spring Boot` | `framework` | `Advanced` | 3 | 2.0 | 1 |

### 3.6 `supp_project_experience` (Sample)
| id | student_id | project_name | domain | role | duration_weeks | technologies_used |
|---|---|---|---|---|---|---|
| 1 | `STU001` | Telemetry Collector Daemon | Cloud Infrastructure | Lead Developer | 12 | Python, Docker, Kubernetes, Prometheus |
| 2 | `STU002` | Banking Ledger Service | Fintech | Backend Engineer | 10 | Java, Spring Boot, PostgreSQL, Docker |
| 3 | `STU004` | Retinal Disease Classifier | AI / Healthcare | ML Research Intern | 14 | Python, PyTorch, OpenCV, CUDA |

### 3.7 `supp_communication_ratings` (Sample)
| id | student_id | verbal_score | written_score | presentation_score | overall_rating | evaluator | evaluation_date |
|---|---|---|---|---|---|---|---|
| 1 | `STU001` | 9.2 | 9.0 | 9.4 | 9.2 | Dr. Priya Sharma | 2026-01-20 |
| 2 | `STU002` | 8.4 | 8.6 | 8.2 | 8.4 | Placement Cell Panel | 2026-01-22 |
| 3 | `STU003` | 7.8 | 8.0 | 7.6 | 7.8 | Placement Cell Panel | 2026-01-22 |
| 4 | `STU004` | 9.5 | 9.6 | 9.4 | 9.5 | Dr. Rajesh Dean | 2026-01-20 |

---

## 4. Centralized Skill Normalization & `skill_module_map` Architecture

### 4.1 Single Source of Truth for Skill Normalization
All skill normalization is implemented in `app/core/skills.py` through `normalize_skill_name()`.
- Common abbreviations and aliases are mapped to canonical institutional forms:
  - `JS`, `js`, `javascript`, `es6` $\rightarrow$ `JavaScript`
  - `TS`, `ts`, `typescript` $\rightarrow$ `TypeScript`
  - `k8s`, `kube`, `kubernetes` $\rightarrow$ `Kubernetes`
  - `Postgres`, `postgres`, `psql` $\rightarrow$ `PostgreSQL`
  - `py`, `python3` $\rightarrow$ `Python`
  - `reactjs`, `react.js` $\rightarrow$ `React`
  - `nodejs`, `node.js` $\rightarrow$ `Node.js`
  - `cpp`, `cplusplus` $\rightarrow$ `C++`
  - `ML` $\rightarrow$ `Machine Learning`
  - `DL` $\rightarrow$ `Deep Learning`
  - `AI` $\rightarrow$ `Artificial Intelligence`
- Synonyms are configured in [`config/skill_synonyms.yaml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/config/skill_synonyms.yaml).

### 4.2 Three-Tier Matching Algorithm
The `SkillModuleMapper` in [`app/services/skill_module_mapper.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/services/skill_module_mapper.py) resolves any skill query through a strict three-tier priority pipeline:
1. **Tier 1 (Exact Match)**: Case-insensitive comparison against the `skills_covered` list and titles in `v_module_catalog`.
2. **Tier 2 (Synonym Match)**: Expansion via `config/skill_synonyms.yaml` matched against module skills and title boundaries.
3. **Tier 3 (Local Embedding Similarity)**:
   - Uses local `all-MiniLM-L6-v2` offline sentence transformer embeddings (384 dimensions).
   - Module composite representation: `f"{title}: {description}. Skills covered: {skills_covered}."`
   - **Documented Threshold**: `DEFAULT_EMBEDDING_THRESHOLD = 0.55`.
   - Any score $\ge 0.55$ returns the highest-scoring catalog module.
   - Any score $< 0.55$ returns `None` (`match_type: 'unmapped'`).
4. **Strict Confinement Invariant**: The mapper can **NEVER** map a skill to a module that does not exist in `v_module_catalog`.
