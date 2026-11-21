# Institutional Data Provenance and Synthetic Data Certification

**Scope**: Datasets in `data/database/` and `data/documents/`  
**Certification Status**: **100% Synthetic & Public Institutional Policy Documentation**  
**Classification**: Non-PII / Synthetic Fixtures  

---

## 1. Overview and Provenance Certification

All student nominal roll records, marks, attendance ledgers, and contact profiles contained in this repository are **artificially generated synthetic records**. No real student personal identifiable information (PII), confidential admissions records, or proprietary personal data exists in this codebase.

### Generator Provenance
- **Generator Script**: `scripts/generate_synthetic_nominal_roll.py`
- **Random Seed**: `42` (Deterministic, reproducible generation)
- **Synthetic Population**: 1,096 first-year undergraduate records distributed across 12 academic engineering departments (ECE, CSE, IT, AI&DS, EEE, MECH, CIVIL, etc.).

---

## 2. Sensitive Personal Field Audit & Synthetic Provenance

Although these records are synthetic, they mirror the realistic field structure of an institutional admission registry. Below is the comprehensive classification of all personal fields and their synthetic generation methodology:

| Field Name | Category | Synthetic Generation Methodology | Exposure Status in SQL Views |
| :--- | :---: | :--- | :---: |
| `AADHAARNO.` | Government ID | 12-digit random integer generated via `generate_aadhaar()` (`[2-9]xxx-xxxx-xxxx`). Not real Aadhaar numbers. | **EXCLUDED** from `v_admitted_students` |
| `STUDENT PHONE NO.` | Contact Info | 10-digit random number starting with fictional cellular prefixes (`98`, `94`, `90`). | **EXCLUDED** from `v_admitted_students` |
| `FATHER PHONE NO.` | Contact Info | Synthetic 10-digit number (`generate_phone("98")`). | **EXCLUDED** from `v_admitted_students` |
| `MOTHER PHONE NO.` | Contact Info | Synthetic 10-digit number (`generate_phone("94")`). | **EXCLUDED** from `v_admitted_students` |
| `ADDRESS` | Location Info | Synthetic combinations of Tamil Nadu district names, postal codes, and fictional street numbers. | **EXCLUDED** from `v_admitted_students` |
| `E MAIL ID` | Online Identity | Fictional domain format: `firstname.lastnameNN@institution.edu`. | **EXCLUDED** from `v_admitted_students` |
| `FATHER INCOME` | Financial | Discrete synthetic income brackets (`250,000` to `1,200,000`). | **EXCLUDED** from `v_admitted_students` |
| `MOTHER INCOME` | Financial | Discrete synthetic income brackets (`0` to `600,000`). | **EXCLUDED** from `v_admitted_students` |
| `DOB` | Demographic | Bounded dates between 01-Jan-2007 and 31-Dec-2008 (simulated 17-18 age group). | **EXCLUDED** from `v_admitted_students` |
| `COMMUNITY` / `CASTE` | Social Category | Standard government quotas (`BC`, `MBC`, `OC`, `SC`, `ST`) assigned via weighted distribution. | **EXCLUDED** from `v_admitted_students` |
| `STUDENT NAME` | Identity | Randomly paired common Indian first and last names. | Retained in view (Required for name queries) |
| `CUTOFF` | Academic | Gaussian distribution matching department cutoff averages (e.g., CSE ~ 188.5, ECE ~ 178.0). | Retained in view |
| `CGPA` | Academic | Simulated CGPA correlated with cutoff score (6.10 - 9.90). | Retained in view |
| `ATTENDANCE_PERCENTAGE` | Academic | Simulated attendance distribution (66.0% - 98.5%). | Retained in view |

---

## 3. Defense-in-Depth Protection Architecture

Even with synthetic data, the AMIPO platform implements a multi-layer privacy boundary:

1. **View-Level Column Whitelisting**:
   - The canonical SQLite view `v_admitted_students` defined in `app/database/views.py` explicitly selects only non-sensitive academic attributes (`cutoff`, `branch`, `allotted_category`, `semester`, `cgpa`, `attendance_percentage`, `technical_skills`, `placement_eligibility_status`).
   - All sensitive columns (`aadhaar_no`, `phone`, `income`, `address`) are dropped at the view boundary.

2. **Predefined Parameterized Templates**:
   - All database queries execute against whitelisted views using parameterized SQL templates. Unrestricted, model-written SQL is disabled by default (`NL_TO_SQL_ENABLED=false`).

3. **Release & Demo Bundle Exclusion**:
   - The raw CSV file (`admitted_students_nominal_roll_2026_2027.csv`) and Excel file (`First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx`) are **strictly excluded** from public release bundles and offline tarball archives (`scripts/offline_bundle.*`).
   - A sanitized sample fixture `data/database/sanitized_nominal_roll_sample.csv` (containing 0 PII columns) is provided for demonstrations.

4. **Zero Cloud Telemetry**:
   - The system operates 100% offline. No query logs, student records, or model embeddings are transmitted to any external server or API.

