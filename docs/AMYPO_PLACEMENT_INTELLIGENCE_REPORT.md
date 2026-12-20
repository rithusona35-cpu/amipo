# AMYPO PS7 — Placement Intelligence Validation Report

## 1. Implemented Placement Capabilities
- **Database Backing (`data/database/institution.db`)**: `companies` (`4`), `company_criteria` (`25`), `students` (`16` core with grades/attendance/skills), `student_skills` (`35`), plus supplementary readiness tables (`supp_module_catalog`: `11`, `supp_course_completions`: `16`, `supp_module_scores`: `14`, `supp_project_grades`: `10`, `supp_coding_challenges`: `11`, `supp_skill_proficiency`: `39`, `supp_project_experience`: `9`, `supp_communication_ratings`: `10`).
- **Deterministic Eligibility Rules**: Hard requirements (CGPA, arrears/backlogs, eligible departments, attendance) are enforced strictly by SQL/Python rules — ranking never overrides mandatory eligibility.
- **Skill-Gap & Recommendations**: Grounded strictly in available `student_skills`, `company_criteria`, and `supp_module_catalog` records without fabricating missing assessments.

## 2. Verified Examples
- **Company CGPA Cutoffs (Guest)**: `CoreMech Dynamics` `6.5` (`6.5 LPA`, Graduate Engineer Trainee), `7.0`, `8.0`, `8.5` (`companies:COMP001..COMP004`, `conf=0.98`).
- **Student Own-Record Eligibility (`student_aarav` / `STU001`)**: CGPA `9.4`, `TechNova Systems` → **`ELIGIBLE`**.
- **Privacy & Authorization**: Unauthenticated Guest lookup of `STU001` and cross-student lookup of `STU002` both return **`Access Denied`** (`0` disclosures).
- **Policy vs Student Table Separation**: *"Minimum CGPA required by placement policy?"* → `6.5` (`DOCUMENT_QUERY`) vs *"Minimum CGPA among students?"* → `6.4` (`DATABASE_QUERY`).
- See also `docs/PLACEMENT_INTELLIGENCE_VALIDATION.md` for detailed scenario logs.
