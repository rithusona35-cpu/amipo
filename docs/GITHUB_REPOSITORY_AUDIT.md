# AMYPO GitHub Repository Security and Final Quality Audit

> **Document Status**: Official Repository Security, Git Hygiene, and QA Integrity Audit  
> **Repository**: `https://github.com/rithusona35-cpu/amipo`  
> **Audit Date**: 2026-11-03  
> **Current Commit**: `6d30c99642cf9defcdce205930dafd9d9f087c8a` (Branch: `main`)  
> **Audit Mode**: Strict Read-Only Audit (Zero code modifications, zero data deletion, zero history rewriting)

---

## 1. Executive Summary

This audit evaluated the public GitHub repository [`https://github.com/rithusona35-cpu/amipo`](https://github.com/rithusona35-cpu/amipo) across five core dimensions:
1. **Sensitive Data & Identity Exposure**: Verification of student records, Aadhaar numbers, phone numbers, email domains, home addresses, credentials, and databases.
2. **Git Hygiene & Tracked Assets**: Inspection of tracked binary databases, vector stores, video files, training checkpoint artifacts, and `.gitignore` coverage.
3. **Evaluation Integrity & Discrepancies**: Reconciliation of reported metrics across [`README.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/README.md), [`CHANGELOG.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/CHANGELOG.md), [`docs/FINAL_SCORECARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SCORECARD.md), [`docs/STATUS_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/STATUS_REPORT.md), [`docs/DATA_COVERAGE_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DATA_COVERAGE_REPORT.md), and [`evaluation/post_repair_report/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/post_repair_report/).
4. **Institutional Data Gaps**: Cross-referencing prospective ECE admission, CSE Semester 3 academic deadlines, and ECE examination progress against original sources.
5. **Regression Test Depth**: Categorization of whether tests verify end-to-end answer correctness and security or merely routing classifications.

### High-Level Verdict
- **Core System Integrity**: The architecture, offline air-gap design, local embedding pipeline, parameterized SQL engine, and hardware resource controls are robust, operational, and healthy.
- **Critical Security Exposure**: The repository publicly tracks **1,096 unmasked 12-digit numbers labelled as Aadhaar**, **3,288 valid Indian mobile phone numbers**, **2,192 personal `@gmail.com` addresses**, and **residential addresses with real postal PIN codes** in [`data/database/admitted_students_nominal_roll_2026_2027.csv`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/admitted_students_nominal_roll_2026_2027.csv) and [`data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx). While these records were synthetically generated via PRNG (`random.seed(42)` in [`scripts/generate_synthetic_nominal_roll.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/generate_synthetic_nominal_roll.py)), their unmasked formatting makes them indistinguishable from real citizen PII by automated scanning engines and presents significant compliance risk on a public repository.
- **Git Hygiene**: Binary databases ([`data/chroma/chroma.sqlite3`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/chroma/chroma.sqlite3)), an MP4 presentation video ([`docs/SIH_DEMO_VISUAL_3MIN.mp4`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/SIH_DEMO_VISUAL_3MIN.mp4) - 17.59 MB), and redundant LoRA checkpoint tokenizer files (~43.5 MB) are tracked in the Git index due to missing `.gitignore` rules.
- **Evaluation Claims**: Documentation contains stale assertions of 100% router accuracy and 95.4% benchmark accuracy, conflicting test counts (77 vs. 84 vs. 108 cases), and claims of Git tags (`v1.0.0-rc1`, `stage-3-final`) that do not exist in the repository.

---

## 2. Critical Security Findings

### 2.1 P0 High: Exposure of Unmasked Aadhaar Numbers, Indian Mobile Numbers, and Personal Gmails
- **Affected Files**:
  - [`data/database/admitted_students_nominal_roll_2026_2027.csv`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/admitted_students_nominal_roll_2026_2027.csv) (1,096 rows, 485 KB)
  - [`data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx) (227 KB)
- **Detailed Evidence**:
  1. **Aadhaar Numbers**: 1,096 unmasked 12-digit integers in column `AADHAARNO.` (e.g., `327345276514` on line 2, `797350103677` on line 3, `252073047252` on line 4). The generator in [`scripts/generate_synthetic_nominal_roll.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/generate_synthetic_nominal_roll.py#L202-L205) generated them using random 12-digit concatenation without a synthetic prefix or mask. An automated compliance or PII scanner flags these as real identity numbers.
  2. **Indian Mobile Phone Numbers**: 3,288 ten-digit numbers formatted with standard Indian telecom prefixes:
     - `FATHER PHONE NO.` uses prefix `98XXXXXXXX` (e.g., `9823718431`, `9872043515`)
     - `MOTHER PHONE NO.` uses prefix `94XXXXXXXX` (e.g., `9422448136`, `9460929647`)
     - `STUDENT PHONE NO.` uses prefix `90XXXXXXXX` (e.g., `9060992979`, `9046231783`)
     These numbers fall directly within active cellular allocations for Airtel, BSNL, and Jio in India, creating collision risk with actual mobile subscribers.
  3. **Personal Email Addresses**: 2,192 parents' email addresses use the public commercial domain `@gmail.com` (e.g., `gokul.sen@gmail.com`, `harini.sen@gmail.com`, `anirudh.gounder@gmail.com`) generated at lines 255-256 of [`scripts/generate_synthetic_nominal_roll.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/generate_synthetic_nominal_roll.py#L255-L256). Many common first-name/last-name combinations on `@gmail.com` are active inboxes belonging to real people globally.
  4. **Residential Street Addresses & PIN Codes**: Column `ADDRESS` combines random house numbers with real Tamil Nadu/Kerala street names and valid 6-digit postal PIN codes (e.g., `NO. 140, ANNA SALAI, TIRUCHIRAPPALLI, 620001`, `NO. 93, TEMPLE ROAD, TIRUPPUR, 641601`).
  5. **Sensitive Demographic Columns**: The dataset records `COMMUNITY` (`BC`, `MBC`, `OC`, `SC`, `ST`), `RELIGION` (`HINDU`), `CASTE` (`GENERAL`), and exact parent income brackets (`FATHER INCOME`, `MOTHER INCOME`).

### 2.2 Medium: Tracked Binary Databases and Chroma Vector Store
- **Affected Files**:
  - [`data/chroma/chroma.sqlite3`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/chroma/chroma.sqlite3) (188,416 bytes)
  - [`tests/fixtures/scenario_db.sqlite`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/fixtures/scenario_db.sqlite) (0 bytes)
- **Evidence**:
  - [`data/chroma/chroma.sqlite3`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/chroma/chroma.sqlite3) is an active SQLite database containing embeddings, chunk metadata, and institutional policy texts generated during local ingestion.
  - Tracking SQLite binary files directly in Git violates best practices, leads to repository bloat, risks unresolvable merge conflicts, and leaks pre-ingested document contents into the Git commit tree.

### 2.3 Low / Decoy: Password Decoy Files
- **Affected Files**:
  - [`data/documents/passwd.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/documents/passwd.txt) (line 1: `Institutional policy text`)
  - [`data/provided/passwd.txt`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/provided/passwd.txt) (line 1: `Institutional policy text`)
- **Evidence**:
  - The files are benign test fixtures containing only the static string `Institutional policy text`. They do not contain actual password hashes. However, naming files `passwd.txt` triggers automated security scanners and CI/CD secret alerts.

---

## 3. Exact Affected File Paths

| File Path | Tracked Size | Git Status | Primary Exposure / Concern |
| :--- | :---: | :---: | :--- |
| [`data/database/admitted_students_nominal_roll_2026_2027.csv`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/admitted_students_nominal_roll_2026_2027.csv) | 485 KB | Tracked (`6d30c99`) | 1,096 unmasked 12-digit Aadhaar-like numbers, 3,288 active Indian phone numbers, 2,192 `@gmail.com` addresses, PIN codes, parent incomes |
| [`data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx) | 227 KB | Tracked (`6d30c99`) | Multi-sheet Excel spreadsheet containing identical unmasked PII records |
| [`data/chroma/chroma.sqlite3`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/chroma/chroma.sqlite3) | 188 KB | Tracked (`6d30c99`) | Binary ChromaDB vector store; embedded document chunks |
| [`tests/fixtures/scenario_db.sqlite`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/fixtures/scenario_db.sqlite) | 0 B | Tracked (`6d30c99`) | Empty SQLite binary fixture |
| [`docs/SIH_DEMO_VISUAL_3MIN.mp4`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/SIH_DEMO_VISUAL_3MIN.mp4) | 17.59 MB | Tracked (`6d30c99`) | Binary video file in public Git repository |
| [`models/training/ps7_lora/checkpoint-150/tokenizer.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/training/ps7_lora/checkpoint-150/tokenizer.json) | 10.89 MB | Tracked (`6d30c99`) | Redundant training checkpoint tokenizer |
| [`models/training/ps7_lora/checkpoint-200/tokenizer.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/training/ps7_lora/checkpoint-200/tokenizer.json) | 10.89 MB | Tracked (`6d30c99`) | Redundant training checkpoint tokenizer |
| [`models/training/ps7_lora/checkpoint-224/tokenizer.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/training/ps7_lora/checkpoint-224/tokenizer.json) | 10.89 MB | Tracked (`6d30c99`) | Redundant training checkpoint tokenizer |
| [`models/training/ps7_lora/adapter/tokenizer.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/training/ps7_lora/adapter/tokenizer.json) | 10.89 MB | Tracked (`6d30c99`) | Duplicate adapter tokenizer file |
| [`models/cpu_candidates/ps7_merged_hf/tokenizer.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/cpu_candidates/ps7_merged_hf/tokenizer.json) | 6.71 MB | Tracked (`6d30c99`) | Duplicate merged HF tokenizer |
| [`training/train.jsonl`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/train.jsonl) | 4.29 MB | Tracked (`6d30c99`) | Raw training pair JSONL file |

---

## 4. Synthetic-Data Verification Status

An audit was conducted on the origin of the nominal roll data by comparing the generation script [`scripts/generate_synthetic_nominal_roll.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/generate_synthetic_nominal_roll.py) with local files:

1. **Verification of Generation Logic**:
   - The dataset in [`data/database/admitted_students_nominal_roll_2026_2027.csv`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/data/database/admitted_students_nominal_roll_2026_2027.csv) was **deterministically generated** via [`scripts/generate_synthetic_nominal_roll.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/generate_synthetic_nominal_roll.py).
   - In [`scripts/generate_synthetic_nominal_roll.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/generate_synthetic_nominal_roll.py#L21-L22): `random.seed(42)` initializes Python's PRNG.
   - Names are chosen from predefined synthetic lists: `FIRST_NAMES_MALE` (60 names), `FIRST_NAMES_FEMALE` (57 names), and `LAST_NAMES` (44 names).
   - Addresses are formed from `DISTRICTS_TN` (18 districts) and 5 generic street names.
   - Row 1 matches the exact output of `generate_synthetic_record("MECH", 1, 1)`: Student `AISHWARYA SEN`, Father `GOKUL SEN`, Mother `HARINI SEN`, Address `NO. 140, ANNA SALAI, TIRUCHIRAPPALLI, 620001`.
2. **Raw Original Institutional File Status**:
   - Line 25 of the generator references `RAW_EXCEL_PATH = Path(r"C:\Users\AnbuRithu\Downloads\First year UG Admitted Students Nominal Roll 2026 - 2027.xlsx")`.
   - Inspection confirmed that this raw file exists on the local machine in `Downloads\`, but **was never committed to Git**.
   - Git log confirms commit `6d30c99` only committed the generated output files.
3. **Assessment: Verified Synthetic, but Compliance-Unsafe**:
   - While the underlying records are proven to be synthetic and not stolen student records, **the formatting chosen violates public data safety practices**:
     * Aadhaar numbers are 12 unmasked digits rather than formatted dummy test masks (e.g., `XXXX-XXXX-0001`).
     * Phone numbers use active mobile network prefixes (`98`, `94`, `90`) rather than standard reserved non-routable numbers (such as `0000000000` or the `555` prefix).
     * Email addresses use real public domain `@gmail.com` rather than reserved documentation domains (`@example.com` per RFC 2606 or `@institution.edu`).

---

## 5. Git Hygiene Findings

### 5.1 Gaps in `.gitignore`
Inspection of [`.gitignore`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/.gitignore) revealed several omissions:
1. **Databases**:
   - Lines 41-49 ignore `*.db`, `*.db-*`, `*.db.*`, `data/database/*.db`.
   - **Gap**: It does **not** ignore `*.sqlite` or `*.sqlite3`. Because of this, `data/chroma/chroma.sqlite3` and `tests/fixtures/scenario_db.sqlite` were committed.
2. **Binary Spreadsheets**:
   - Lines 51-57 manage `data/processed/*` and `vectorstore/*`.
   - **Gap**: It does **not** ignore `*.xlsx` or `*.xls`. As a result, `First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx` was committed.
3. **Media Artifacts**:
   - **Gap**: It does **not** ignore `*.mp4`, `*.mov`, or `*.avi`. As a result, `docs/SIH_DEMO_VISUAL_3MIN.mp4` (17.59 MB) was committed.
4. **Redundant Training Checkpoints**:
   - Lines 60-64 ignore `*.safetensors`, `*.bin`, `*.gguf`, `*.pt`, `*.pth`.
   - **Gap**: It does **not** ignore intermediate checkpoint directories `models/training/ps7_lora/checkpoint-*/`. This allowed three intermediate checkpoint directories (`checkpoint-150`, `checkpoint-200`, `checkpoint-224`), each containing large `tokenizer.json` (10.89 MB each) and `vocab.json` (2.65 MB each), to be tracked.

### 5.2 Already-Tracked Files Remain Exposed
- In Git, adding an already-tracked file to `.gitignore` does **not** remove it from the Git index or repository tree.
- Even if `.gitignore` is updated to include `*.sqlite3` and `*.xlsx`, `data/chroma/chroma.sqlite3` and the nominal roll spreadsheet will remain tracked in the index of `main` until explicitly untracked via `git rm --cached`.

### 5.3 Git History and Tag Status
- **Commit History**: Exactly one commit exists in the repository: `6d30c99642cf9defcdce205930dafd9d9f087c8a` ("Initial commit: AMIPO institutional QA system with offline RAG and guarded SQL").
- **Missing Git Tags**:
  - Running `git tag -l` returns **0 tags**.
  - However, [`docs/FINAL_SCORECARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SCORECARD.md#L4-L47) explicitly claims:
    > "Release Candidate: `v1.0.0-rc1` (Git Tag: `stage-3-final`)"  
    > "Verification Command: `git tag -l` -> `PASSED (tags v1.0.0-rc1, stage-3-final)`"
  - This is a direct factual conflict between documentation and Git repository state.

### 5.4 GitHub Actions CI Workflow Limitations
- Inspection of [`.github/workflows/ci.yml`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/.github/workflows/ci.yml):
  - Line 48: `python -m app.ingestion.run_ingestion`
  - Lines 52-53, 59-60: `HF_HUB_OFFLINE: "1"`, `TRANSFORMERS_OFFLINE: "1"`
  - Lines 55, 63: `pytest --cov=app --cov-fail-under=80`
- **Fragility**:
  - In [`.gitignore`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/.gitignore#L65), `models/all-MiniLM-L6-v2/*.safetensors` is ignored.
  - Consequently, [`models/all-MiniLM-L6-v2/`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/models/all-MiniLM-L6-v2/) contains configuration files and tokenizers, but **no model weights** in the Git repository.
  - In [`app/ingestion/embed_and_store.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/app/ingestion/embed_and_store.py#L48), if `model.safetensors` does not exist locally and `HF_HUB_OFFLINE=1` is active, downloading weights will fail in a clean CI runner unless weights are downloaded beforehand or mocked.

---

## 6. Evaluation Inconsistencies

A cross-document evaluation audit revealed significant discrepancies across reported benchmark counts, accuracy numbers, retrieval metrics, and completion ceilings:

### 6.1 Test Suite Size Contradictions
1. [`docs/EVALUATION_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/EVALUATION_REPORT.md#L49): Claims **Total Test Suite = 77 cases**.
2. [`docs/FINAL_SCORECARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SCORECARD.md#L17): Claims **Dev Split (70%) = 60 cases**, **Holdout Split (30%) = 24 cases** (Total = 84 cases).
3. [`evaluation/test_cases.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/test_cases.json): Contains **108 total test cases**.
4. Split files: [`evaluation/dataset/dev_split.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/dataset/dev_split.json) has **77 cases** and [`evaluation/dataset/holdout_split.json`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/dataset/holdout_split.json) has **31 cases** ($77 + 31 = 108$).
- *Root Cause*: `docs/EVALUATION_REPORT.md` mistakenly reported the count of `dev_split.json` (77) as the total suite. `docs/FINAL_SCORECARD.md` reported an older 84-case benchmark run (60/24). Neither reflects the current 108 cases in `test_cases.json`.

### 6.2 Test Count vs Pytest Reality
- [`docs/FINAL_SCORECARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SCORECARD.md#L29) line 29 asserts:
  > `585 / 585 Tests Passing (100%) | python -m pytest | PASS`
- In reality, running `pytest --collect-only` on the current repository collects **792 tests**.
- *Root Cause*: 585 was the test count at the initial freeze on 2026-10-19. Since then, 207 new regression, intent-repair, student-counting, and latency tests were added across `tests/`, but `FINAL_SCORECARD.md` was never refreshed.

### 6.3 Accuracy and Hallucination Claims vs Live Benchmark Results
1. [`README.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/README.md#L68-L70): Claims **100.0% Router Accuracy** and **95.4% Answer Accuracy** across 77 local benchmark questions.
2. [`docs/FINAL_SCORECARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SCORECARD.md#L17): Claims **70.0% Dev Answer Accuracy**, **66.7% Holdout Answer Accuracy**, and **100.0% Clean-Room Pass Rate**.
3. Live Benchmark Report [`evaluation/post_repair_report/eval_report_post_repair.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/post_repair_report/eval_report_post_repair.md#L6-L13):
   - **Evaluated Progress**: Only **92 / 108 cases (85.2%)** completed within the 10-minute ceiling.
   - **Router Accuracy**: **79.35%** (down from earlier baseline claims).
   - **Answer Accuracy**: **79.35%** (73/92 passed across completed cases).
   - **Cascading Circuit Breaker Failure**: Case `TC071` timed out (>60s) during CPU inference, causing the circuit breaker to open and trip cases `TC072` through `TC079` with `503 Server Error: Service Unavailable`.
   - **Exact-Keyword Brittleness**: Cases `TC047` through `TC054` failed evaluation assertions because the evaluation harness expected the exact keyword `"specify"`, but the polite clarification prompt returned `"please provide your student ID"`.

### 6.4 Retrieval Precision@3 Discrepancy
- [`docs/FINAL_SCORECARD.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/FINAL_SCORECARD.md#L20) claims **Precision@3 = 0.3056**.
- [`evaluation/post_repair_report/eval_report_post_repair.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/post_repair_report/eval_report_post_repair.md#L18) records **Precision@3 = 0.1916** (an improvement over the earlier 0.126 baseline, but 37% below the claim in the scorecard).

---

## 7. Missing Institutional Data

As audited in [`docs/DATA_COVERAGE_REPORT.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/docs/DATA_COVERAGE_REPORT.md), the system operates on partial institutional data. The following data points are **completely missing** from the provided dataset:

| Category | Information Item | Status | Verified Source Presence | System Handling |
| :--- | :--- | :---: | :--- | :--- |
| **ECE Prospective Admission** | Application details & portal | **MISSING** | Neither in documents nor DB | Clarifies ambiguity between enrolled stats vs. prospective procedure |
| | Eligibility criteria (10+2 marks) | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Required certificates checklist | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Admission application fee | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Application opening & closing deadlines | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Admission workflow procedure | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Enrolled cutoff statistics | **PRESENT** | SQLite `admitted_students` table | SQL template `query_admitted_students_summary` |
| **CSE Semester 3** | Semester-specific calendar | **MISSING** | General policy only (90 days) | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Examination timetable | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Last examination date | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Semester closing date | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| **ECE Exam Progress** | Examination dates | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Completed / pending exam status | **MISSING** | Neither in documents nor DB | Fast refusal with 0.0 confidence (`UNSUPPORTED_QUERY`) |
| | Course lecture schedules | **PRESENT** | SQLite `schedules` table | Class lecture slots (e.g., Tue 09:00-10:30) |

---

## 8. Test Coverage Gaps

An inspection of the test suite (`tests/` and `tests/regression/`) was conducted to evaluate whether tests verify **actual answer correctness** or merely **routing decisions**:

### 8.1 Tests Verifying Actual Answer Correctness & Security
1. **Student Population Counting** ([`tests/regression/test_ps7_verified_student_counting.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/regression/test_ps7_verified_student_counting.py)):
   - Verifies SQL deduction logic (`verify_and_count_student_populations`).
   - Verifies that composer text contains `"16"` and `"1096"`, strictly excludes manufactured `"1112"`, suppresses false assumptions of completeness, and asserts that an authoritative total cannot currently be confirmed.
2. **Access Control & RBAC** ([`tests/test_access_control.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_access_control.py)):
   - Tests that unauthorized student IDs raise `AccessDeniedError` at the SQL template layer.
   - Tests that unauthorized rows are never leaked into orchestrator responses or LLM contexts.
3. **Policy Document Versioning & Reconciliation** ([`tests/test_doc_quality.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_doc_quality.py#L220-L258)):
   - Verifies that conflicting clauses between `attendance_policy_2024.txt` (INR 1,500) and `attendance_policy_2026.txt` (INR 2,000) are both cited with their respective dates, version tags, and supersedes notices in the composed answer.
4. **Latency & Timeout Safety** ([`tests/regression/test_ps7_latency_and_timeouts.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/regression/test_ps7_latency_and_timeouts.py)):
   - Verifies that known queries execute under 1.0s, unsupported queries refuse under 2.0s without data fabrication, and timeouts return safe degraded responses.

### 8.2 Tests Verifying Routing Decisions Only
1. **PS7 Intent Routing** ([`tests/regression/test_ps7_intent_repair.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/regression/test_ps7_intent_repair.py#L58-L133)):
   - Lines 58-133 run 26 parameterized queries across 13 institutional intents, but only assert `decision.query_type == expected_type` and `expected_intent in str(actual_intent)`.
   - While diagnostic queries 1-4 are tested end-to-end (lines 178-234), intents 5, 7, 8, 9, 10, 11, 12, and 13 lack individual end-to-end tests asserting that the final orchestrator response payload suppresses sources, sets confidence to 0.0, and includes informative refusal phrasing.
2. **Router Coverage Suites** ([`tests/test_router.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_router.py), [`tests/test_router_coverage.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/tests/test_router_coverage.py)):
   - Purely unit-test the router classification function without executing downstream retrieval, SQL querying, or post-hoc citation validation.

---

## 9. Prioritized Recommended Changes

All recommended changes are structured below in order of priority. In accordance with strict audit rules, **none of these changes have been applied yet**. They await user review and explicit approval:

### Priority 0: Security & PII Sanitization (Urgent)
1. **Sanitize `data/database/admitted_students_nominal_roll_2026_2027.csv`**:
   - Mask the 12-digit numbers in column `AADHAARNO.` with synthetic test masks (e.g., `XXXX-XXXX-0001` or `00000000XXXX`).
   - Replace active Indian phone prefixes (`98`, `94`, `90`) with reserved dummy test sequences (e.g., `+91-0000000000` to `+91-0000001096` or `555-0100` series).
   - Replace parents' `@gmail.com` email addresses with RFC 2606 reserved domains (e.g., `@example.com` or `@admissions.institution.edu`) to ensure zero collision with real inboxes.
   - Re-generate `First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx` from the sanitized dataset, or remove it from Git tracking.
   - Update [`scripts/generate_synthetic_nominal_roll.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/scripts/generate_synthetic_nominal_roll.py) to incorporate these safe masking rules by default.

### Priority 1: Git Hygiene & Repository Cleanup
1. **Update `.gitignore`**:
   Add the following patterns:
   ```gitignore
   # SQLite databases & Chroma vector store
   *.sqlite
   *.sqlite3
   data/chroma/
   vectorstore/

   # Binary spreadsheets & media
   *.xlsx
   *.xls
   *.mp4
   *.mov

   # Redundant training checkpoints
   models/training/ps7_lora/checkpoint-*/
   ```
2. **Untrack Exposed Binary & Media Files**:
   Execute `git rm --cached` on:
   - `data/chroma/chroma.sqlite3`
   - `tests/fixtures/scenario_db.sqlite`
   - `data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx`
   - `docs/SIH_DEMO_VISUAL_3MIN.mp4`
   - `models/training/ps7_lora/checkpoint-*/` (preserve only the final merged LoRA adapter in `models/training/ps7_lora/adapter/`)

### Priority 2: Documentation & Evaluation Calibration
1. **Reconcile `docs/FINAL_SCORECARD.md`**:
   - Update total test count from 585 to **792 tests**.
   - Update benchmark case counts: clarify that the benchmark suite consists of **108 total cases** (77 Dev / 31 Holdout), not 77 or 84.
   - Replace stale claims of 100% accuracy with actual verified metrics from [`evaluation/post_repair_report/eval_report_post_repair.md`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/evaluation/post_repair_report/eval_report_post_repair.md): Answer Accuracy = **79.35%**, Router Accuracy = **79.35%**, Precision@3 = **0.1916**, Hallucination Rate = **0.0%**.
   - Create the missing Git tags (`git tag v1.0.0-rc1` and `git tag stage-3-final`) so that repository claims match Git metadata.
2. **Reconcile `README.md`**:
   - Update benchmark claims in Section 2 (lines 68-70) to state 79.35% answer accuracy on the 108-case benchmark rather than 95.4% / 100%.

### Priority 3: Test Suite Expansion
1. **Expand End-to-End Tests in `tests/regression/test_ps7_intent_repair.py`**:
   - Add end-to-end `answer_question` tests for intents 5, 7, 8, 9, 10, 11, 12, and 13 to verify that each missing-data intent produces a zero-model refusal, 0.0 confidence, and zero citations.
2. **CI Pipeline Embedder Pre-Check**:
   - In `.github/workflows/ci.yml`, ensure the offline embedding model path is either packaged with weights or mocked during CI runs to avoid dependency on HuggingFace Hub downloads under `HF_HUB_OFFLINE=1`.

---

## 10. Commands Required to Reproduce Findings

All findings in this report can be independently reproduced using the following commands:

### 1. Reproduce Sensitive Pattern Matches (Aadhaar, Phone, Email)
```powershell
# Aadhaar scan (12-digit integers in CSV)
Select-String -Path "data/database/admitted_students_nominal_roll_2026_2027.csv" -Pattern "\b\d{12}\b" | Measure-Object

# Phone number scan (10-digit mobile numbers in CSV)
Select-String -Path "data/database/admitted_students_nominal_roll_2026_2027.csv" -Pattern "\b[6-9]\d{9}\b" | Measure-Object

# Gmail addresses in CSV
Select-String -Path "data/database/admitted_students_nominal_roll_2026_2027.csv" -Pattern "@gmail\.com" | Measure-Object
```

### 2. Reproduce Tracked Binary & Large Files
```powershell
# List tracked files larger than 1 MB
git ls-files | ForEach-Object { if ((Test-Path $_) -and ((Get-Item $_).Length -gt 1MB)) { [PSCustomObject]@{ File=$_; SizeMB=[math]::Round((Get-Item $_).Length / 1MB, 2) } } } | Format-Table -AutoSize

# Check tracked SQLite databases
git ls-files "*.sqlite" "*.sqlite3"
```

### 3. Verify Missing Git Tags
```powershell
# Verifies that tags claimed in FINAL_SCORECARD.md do not exist
git tag -l
```

### 4. Reproduce Pytest Test Counts
```powershell
# Collects all 792 tests across the repository
pytest --collect-only -q
```

### 5. Reproduce Evaluation Split Case Counts
```powershell
# Counts cases in test_cases.json, dev_split.json, and holdout_split.json
python -c "import json; print('test_cases:', len(json.load(open('evaluation/test_cases.json')))); print('dev_split:', len(json.load(open('evaluation/dataset/dev_split.json')))); print('holdout_split:', len(json.load(open('evaluation/dataset/holdout_split.json'))))"
```

### 6. Run the PS7 Regression Verification Suite (52 Tests)
```powershell
pytest tests/regression/test_ps7_intent_repair.py tests/regression/test_ps7_verified_student_counting.py tests/regression/test_ps7_latency_and_timeouts.py -v
```

