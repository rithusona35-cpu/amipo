# Institutional Data Coverage Audit Report (PS7)

**Audit Date**: 2026-11-02  
**Scope**: Verification of institutional dataset coverage for:
1. ECE Prospective Admission (Application details, eligibility, certificates, fees, deadlines, procedure).
2. CSE Semester 3 Academic Deadlines (Semester calendar, exam timetable, last exam date, semester closing date).
3. ECE Examination Progress (Subject names, exam dates, exam status, completed vs pending status, academic year & semester).

---

## 1. Audit Scope & Methodology

This audit conducted an exhaustive multi-layer inspection across the institutional QA system:
1. **Original Files**: All raw files in `data/provided/` and `data/documents/`.
2. **SQLite Relational Store**: All 21 tables and 17 views in `data/database/institution.db`.
3. **Document Ingestion**: Parsing and chunking manifests in `data/processed/ingestion_manifest.json` and `data/processed/chunks.json`.
4. **Vector Store**: ChromaDB collection `institutional_knowledge` and embedding metadata.
5. **Academic Calendar & Examination Policies**: `academic_calendar_policy.pdf`, `exam_policy.pdf`, and `fee_structure_2026.txt`.

---

## 2. Comprehensive Data Coverage Matrix

| Category | Information Item | Coverage Status | Source Object / Location | Notes / Evidentiary Findings |
| :--- | :--- | :---: | :--- | :--- |
| **ECE Admission** | Application details | **PARTIAL** | DB `admitted_students`, `v_admitted_students` | Enrolled student records exist (application numbers, admission dates, seat quotas). Prospective application details/portal are MISSING. |
| | Eligibility criteria | **MISSING** | None | No minimum 10+2 marks, subject requirements, or academic prerequisites exist in any document or table. |
| | Required certificates | **MISSING** | None | No document checklist (TC, 10th/12th marksheet, community cert) exists. Only `file_dues` status appears in DB. |
| | Application fee | **MISSING** | None | `fee_structure_2026.txt` lists tuition, hostel, exam, and condonation fees, but NO admission application fee. |
| | Application start date | **MISSING** | None | Admission opening/start dates for application cycles do not exist. |
| | Application closing date | **MISSING** | None | Application deadlines do not exist. |
| | Admission procedure | **MISSING** | None | No prospectus or admission workflow documentation exists. |
| | Admission cutoff stats | **PRESENT** | DB `admitted_students` via template `query_admitted_students_summary` | 186 admitted ECE students. Avg cutoff: 178.73, Min: 157.34, Max: 199.50. Correctly exposed. |
| **CSE Semester 3** | Semester calendar | **MISSING** | None | `academic_calendar_policy.pdf` contains only general policies (90 days, 6-day week). Specific Semester 3 calendar is absent. |
| | Examination timetable | **MISSING** | None | No end-semester examination timetable exists. |
| | Last examination date | **MISSING** | None | No exam date sheet or last exam date exists. |
| | Semester closing date | **MISSING** | None | No semester closing date exists. |
| **ECE Exam Progress** | Subject names | **PRESENT** | DB `schedules`, `grades` | EC301 (Signals and Systems), EC302 (Microprocessors), EC305 (VLSI Design Workshop), EC201 (Analog Circuits). |
| | Examination dates | **MISSING** | None | `schedules` lists only recurring weekly lecture class slots (e.g. Tue 09:00-10:30), NOT exam dates. |
| | Examination status | **MISSING** | None | No examination tracking table or progress status ledger exists. |
| | Completed / pending status | **MISSING** | None | Individual course completion history exists in `supp_course_completions` (past credits), but live exam progress is absent. |
| | Academic year & semester | **PARTIAL** | DB `students`, `grades` | Senior student cohorts are semesters 4 and 6. Ongoing semester examination rosters are absent. |

---

## 3. Classification of Statuses

Each category is classified into one of four verified statuses:

1. **Present and correctly indexed**:
   - `admitted_students_summary(branch='ECE')`: Cutoffs, quotas, and counts are in SQLite and bound to deterministic query templates.
   - `schedules(course_code='EC301')`: Class lecture schedules are in SQLite and bound to `query_course_schedule`.
   - General policies: `academic_calendar_policy.pdf` (6 chunks), `exam_policy.pdf` (5 chunks), and `fee_structure_2026.txt` (5 chunks) are indexed in ChromaDB.

2. **Present in original files but not indexed**:
   - **None**. All provided text and PDF policy documents in `data/documents/` are 100% ingested into `data/processed/chunks.json` (58 chunks) and embedded in ChromaDB `institutional_knowledge`.
   - `scanned_circular.pdf` is an empty 1-page test PDF (518 bytes) containing 0 text characters, correctly flagged with `warning_empty`.

3. **Present in database but not exposed through a safe query template**:
   - **None**. All relevant operational views (`v_admitted_students`, `v_schedules`, `v_students`, `v_grades`, `v_attendance`) have corresponding parameterized query templates in `app/database/query_templates.py`.

4. **Missing entirely**:
   - ECE Prospective Admission Brochure (eligibility criteria, application procedure, required certificates, application fee, application deadlines).
   - CSE Semester 3 Academic Calendar & Session Dates (semester start/end dates, term closing date).
   - Institutional Centralized Examination Timetables & Progress Tracking Ledgers (subject-wise exam dates, conducted/pending exam status).

---

## 4. Evidentiary Standards for Completed Examinations

Under Section 9 of the institutional audit:
> **"For completed examinations, require explicit completion evidence. A scheduled examination must not automatically be classified as completed."**

1. **Prohibition of Inference**: Class lecture schedules in `schedules` describe planned recurring lecture hours, not examinations. Mounting an examination on a calendar does not constitute proof that the examination was conducted or completed.
2. **Standard of Proof**: An examination can only be reported as "completed" if attested by an authoritative examination ledger with an explicit status (`Conducted`, `Evaluated`, `Results Published`) or a transcript entry in `grades`.
3. **Pipeline Action**: In the absence of an authoritative examination ledger, queries inquiring about completed or pending examinations for a department fast-refuse with:
   - `answer`: *"I could not find sufficient information in the available institutional data."*
   - `confidence`: `0.0`
   - `refusal_reason`: `"no_evidence"`
   - `sources`: `[]`

---

## 5. Required Official Institutional Documents

To support these query families without fabricating data, the institution must supply:
1. `Institutional Admission Information Brochure & Prospectus 2026-2027` (document).
2. `Official Academic Calendar & Session Schedule (Autumn Semester 2025-2026)` (document).
3. `Centralized End-Semester Examination Timetable & Progress Log` (document/table).

