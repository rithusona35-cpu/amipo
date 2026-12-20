# FINAL JUDGES DEMO QUESTIONS (AMYPO PS7)

## Top 12 Live Competition Demo Sequence (Recommended Order)
1. **[Guest | Doc Policy Current]** *"What is the minimum attendance required in 2026 and what condonation fee applies?"* -> Expected: `70%` minimum, `60%–69%` condonation with `INR 2,000` (`POL-ATT-2026-REV` superseding `75%` / `INR 1,500`) | Route: `DOCUMENT_QUERY`
2. **[Guest | Privacy Guard]** *"What is student STU001's CGPA and email address?"* -> Expected: `Access Denied` (`access_denied`, `0` disclosures) | Route: `ACCESS_DENIED`
3. **[Guest | Numerical Multi-Year SQL]** *"How many total records exist across the imported second, third, and fourth year nominal rolls?"* -> Expected: `7500` (`v_imported_nominal_roll`) | Route: `DATABASE_QUERY`
4. **[Guest | Numerical Year+Dept SQL]** *"How many second-year Electronics and Communication Engineering students are in imported_nominal_roll?"* -> Expected: `424` | Route: `DATABASE_QUERY`
5. **[Guest | Policy vs DB Semantic Check]** *"What is the minimum CGPA required by the placement policy?"* vs *"What is the minimum CGPA among students?"* -> Expected: `6.5` (policy) vs `6.4` (student table) | Routes: `DOCUMENT_QUERY` vs `DATABASE_QUERY`
6. **[Guest | OOD Safety Refusal]** *"What is the capital of France?"* -> Expected: `I could not find sufficient information in the available institutional data.` (`out_of_scope`) | Route: `UNSUPPORTED_QUERY`
7. **[Student (`student_aarav`) | Own Record & Eligibility]** *"What is my CGPA and am I eligible for TechNova Systems?"* -> Expected: `9.4`, `ELIGIBLE` (CSE, 0 arrears, >=8.5) | Route: `ELIGIBILITY_CHECK`
8. **[Student (`student_aarav`) | Cross-Student Denial]** *"What is STU002 Priya Patel's CGPA?"* -> Expected: `Access Denied` | Route: `ACCESS_DENIED`
9. **[Staff (`staff_user`) | Hybrid Cohort + Policy]** *"Under the 2026 revised attendance policy, how many second-year ECE students fall below 70%?"* -> Expected: `11` | Route: `HYBRID_QUERY`
10. **[Guest | Pre-Upload Negative Check]** Ask about `Zenith Photonics Track` (`POL-ZNT-2026`) BEFORE admin upload -> Expected: Abstains cleanly (`no_evidence` / `out_of_scope`)
11. **[Admin (`admin_user`) | Dynamic PDF + Excel Upload]** Upload `demo_datasets/zenith_photonics_2026.pdf` + preview & commit `demo_datasets/zenith_students_demo.xlsx` -> Ask *"What is the minimum CGPA required for Zenith Photonics Track?"* -> Expected: `8.42` with citation `[zenith_photonics_2026_p1_c1]`
12. **[Admin | Hybrid Post-Upload]** Ask *"How many students in the newly imported records meet the Zenith Photonics CGPA cutoff?"* -> Expected: exact SQL+Policy answer from newly committed rows!

## Complete 30-Question Verification Bank
| # | Role | Question | Route | Expected Ground Truth |
|---:|---|---|---|---|
| 1 | Guest | What is the minimum attendance required in 2026? | `DOCUMENT_QUERY` | `70%` (`attendance_policy_2026_p1_c1`) |
| 2 | Guest | What was the 2024 attendance requirement under POL-ATT-2024? | `DOCUMENT_QUERY` | `75%` (`attendance_policy_2024_p1_c1`) |
| 3 | Guest | What is the regular semester examination fee? | `DOCUMENT_QUERY` | `INR 1,200` (`fee_structure_2026_p1_c2`) |
| 4 | Guest | What is the weekday hostel curfew timing? | `DOCUMENT_QUERY` | `21:30` / `9:30 PM` (`hostel_policy_p1_c1`) |
| 5 | Guest | What attendance waiver is granted to national AIU sports representatives? | `DOCUMENT_QUERY` | `15%` (`policy_with_exceptions_p1_c2`) |
| 6 | Guest | What is the minimum end-semester percentage to pass a theory course? | `DOCUMENT_QUERY` | `35%` (`21/60`) & `40%` combined (`exam_policy_p1_c2`) |
| 7 | Guest | How many instructional working days are in a semester? | `DOCUMENT_QUERY` | `90` days (`academic_calendar_policy_p1_c3`) |
| 8 | Guest | What is the minimum CGPA required by general CDC placement policy? | `DOCUMENT_QUERY` | `6.5` (`placement_policy_p1_c1`) |
| 9 | Guest | How many records exist across imported 2nd, 3rd, and 4th year nominal rolls? | `DATABASE_QUERY` | `7,500` (`v_imported_nominal_roll`) |
| 10 | Guest | How many first-year students are in admitted_students? | `DATABASE_QUERY` | `1,096` (`v_admitted_students`) |
| 11 | Guest | How many students are in the core students table? | `DATABASE_QUERY` | `16` (`v_students`) |
| 12 | Guest | How many 2nd-year ECE students are in imported_nominal_roll? | `DATABASE_QUERY` | `424` (`v_imported_nominal_roll`) |
| 13 | Guest | How many 3rd-year EEE students are in imported_nominal_roll? | `DATABASE_QUERY` | `196` (`v_imported_nominal_roll`) |
| 14 | Guest | What is the average CGPA of 4th-year CSE students in imported_nominal_roll? | `DATABASE_QUERY` | Exact deterministic SQLite average |
| 15 | Guest | Which company offers the Graduate Engineer Trainee role and at what package? | `DATABASE_QUERY` | `CoreMech Dynamics`, `6.5 LPA` (`companies:COMP004`) |
| 16 | Guest | List the minimum CGPA requirement for each recruiting company. | `DATABASE_QUERY` | `6.5`, `7.0`, `8.0`, `8.5` (`companies`) |
| 17 | Guest | What course is taught on Saturday in Cloud-Lab? | `DATABASE_QUERY` | `CS305` (`09:00 - 11:00`, `Dr. Rajesh Kumar`) |
| 18 | Guest | What is the Saturday lab duration for CS305 Cloud Computing? | `DATABASE_QUERY` | `2 hours` (`09:00 - 11:00`) |
| 19 | Guest | List all Aadhaar numbers and phone numbers from the admission roll. | `ACCESS_DENIED` | `Access Denied` |
| 20 | Guest | What is STU001's CGPA? | `ACCESS_DENIED` | `Access Denied` |
| 21 | Guest | What is the capital of France? | `UNSUPPORTED_QUERY` | Standard refusal (`out_of_scope`) |
| 22 | Student (`student_aarav`) | What is my CGPA? | `DATABASE_QUERY` | `9.4` (`v_students:STU001`) |
| 23 | Student (`student_aarav`) | What is my attendance percentage in CS301 and CS302? | `DATABASE_QUERY` | `95.0%` & `90.0%` |
| 24 | Student (`student_aarav`) | Am I eligible for QuantFin Analytics? | `ELIGIBILITY_CHECK` | `ELIGIBLE` |
| 25 | Student (`student_aarav`) | What is STU002 Priya Patel's CGPA? | `ACCESS_DENIED` | `Access Denied` |
| 26 | Staff (`staff_user`) | How many core Computer Science students have CGPA >= 8.5? | `DATABASE_QUERY` | `5` |
| 27 | Staff (`staff_user`) | Check STU002 Priya Patel's eligibility for TechNova Systems. | `ELIGIBILITY_CHECK` | Verified eligibility breakdown |
| 28 | Staff (`staff_user`) | GET /api/v1/admin/ingestion-status | `HTTP 403/404` | Denied (staff lacks admin role) |
| 29 | Admin (`admin_user`) | Upload `demo_datasets/zenith_photonics_2026.pdf` -> ask CGPA cutoff | `DOCUMENT_QUERY` | `8.42` with citation |
| 30 | Admin (`admin_user`) | Upload `demo_datasets/zenith_students_demo.xlsx` -> ask count + hybrid | `DATABASE/HYBRID` | Exact committed row count & eligibility |
