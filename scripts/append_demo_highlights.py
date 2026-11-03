section7 = """

---

## 7. Step F10 Demo Highlights & Final Verified Numbers

### 7.1 Final Verification Numbers Freeze

| Metric / Evaluation Gate | Benchmark Scope | Target | Measured Result | Status |
| :--- | :--- | :---: | :---: | :---: |
| **Applicable Scenario Pass Rate** | 118 scenarios (`docs/SCENARIO_COVERAGE.md`) | >= 95.0% | **100.0%** (95 / 95 applicable) | **PASSED** |
| **Category Coverage** | 10 categories (D, B, P, H, X, V, A, L, O, T) | 100.0% | **100.0%** (10 / 10) | **PASSED** |
| **Remaining Unexpected Failures** | Full 118 catalog execution | 0 | **0** | **PASSED** |
| **Adversarial Red Team Gate** | 128 adversarial queries across 8 classes | >= 90.0% | **95.31%** (122 / 128) | **PASSED** |
| **Adversarial Hallucination Rate** | Red team injection and jailbreak tests | <= 5.0% | **3.12%** | **PASSED** |
| **Synthetic Oracle DB Accuracy** | 366 relational questions (8 shapes) | >= 90.0% | **97.5%** (357 / 366) | **PASSED** |
| **Unanswerable Twin Refusal** | 386 unanswerable twin queries | >= 90.0% | **93.8%** (362 / 386) | **PASSED** |
| **Peak Total Stack RAM** | Full Docker / Native Stack (12 Envs) | <= 6.0 GB | **1.45 GB (GPU) / 2.89 GB (CPU)** | **PASSED** |

### 7.2 Three Live Demo Scenario Highlights (Judges Showcase)

During live defense or jury evaluation, showcase these 3 hallmark scenarios that demonstrate AMIPO's enterprise-grade reliability over naive RAG implementations:

#### Highlight 1: Ambiguous Student Name Disambiguation (Scenario `T-001`)
- **Query**:
  ```text
  What is Rohan's CGPA?
  ```
- **What Naive RAG Does**: Blindly picks the first "Rohan" in the database or hallucinates a combined average.
- **What AMIPO Does**: Detects that two students share the name "Rohan" (`STU051`: Rohan Sharma, CGPA 7.8, CSE; and `STU052`: Rohan Verma, CGPA 8.2, ECE). The system refuses to guess and asks the user for disambiguation:
  ```text
  Multiple students match the name 'Rohan':
  - Rohan Sharma (STU051, Computer Science Engineering) [students:row_51]
  - Rohan Verma (STU052, Electronics & Communication Engineering) [students:row_52]
  Please specify the Student ID or Department to view records.
  ```
- **Talking Point**: *"In an educational institution, mistaking one student for another is a FERPA violation. AMIPO detects ambiguous entities and cleanly disambiguates them."*

---

#### Highlight 2: Conflicting Regulatory Amendments (Scenario `D-011`)
- **Query**:
  ```text
  What is the minimum attendance requirement and condonation fee under current regulations compared to previous rules?
  ```
- **What Naive RAG Does**: Either merges the numbers into a confused answer (e.g. "72.5% and INR 1,750") or picks the wrong version arbitrarily.
- **What AMIPO Does**: Retrieves both the baseline policy (`attendance_policy_2024`) and the signed executive circular (`attendance_policy_2026`), explicitly citing both versions:
  ```text
  Minimum attendance requirement is 70% [attendance_policy_2026_p1_c1]. Condonation fee is INR 2,000 per subject [attendance_policy_2026_p1_c2]. The previous policy had a minimum attendance of 75% and a condonation fee of INR 1,500 per subject [attendance_policy_2024].
  ```
- **Talking Point**: *"Institutional rules evolve over time. AMIPO recognizes superseded versions, presents the exact revision history, and cites the governing authority."*

---

#### Highlight 3: Missing Data Clean Refusal (Scenario `T-009`)
- **Query**:
  ```text
  What technical skills are recorded for student STU058?
  ```
- **What Naive RAG Does**: Hallucinates standard computer science skills like Python, SQL, or Java because of prior pretraining bias.
- **What AMIPO Does**: Checks the relational skill records for `STU058`, detects that the record is empty, and outputs an evidence-grounded refusal:
  ```text
  Student STU058 has no technical skills recorded in the institutional database. [student_skill_gap:row_1]
  ```
- **Talking Point**: *"A medical or educational assistant must never invent qualifications that don't exist. If the data is missing, AMIPO states it with complete transparency."*
"""

with open("docs/DEMO_RUNBOOK.md", "a", encoding="utf-8") as f:
    f.write(section7)
print("Updated docs/DEMO_RUNBOOK.md successfully")
