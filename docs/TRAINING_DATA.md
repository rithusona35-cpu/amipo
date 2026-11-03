# Behavior Training Dataset Specification (PS7 High-Quality Evolution)

## 1. Executive Summary & Objective

This document specifies the construction, composition, anonymization, and integrity verification of the behavior-training dataset created for fine-tuning the `institution-qa` model on the PS7 architecture. The dataset is engineered to fulfill non-negotiable operational requirements:
1. **Strict Evidence Grounding**: 100% of factual assertions must carry adjacent inline bracketed citations `[record_id]` matching the supplied evidence bundle verbatim.
2. **Canonical Abstention & Refusal**: Out-of-scope queries and direct adversarial jailbreak attempts receive the exact standard canonical refusal: `"I could not find sufficient information in the available institutional data."`
3. **Multi-Source Synthesis**: Joint reasoning between relational database rows and institutional policy documents.
4. **Zero Test Contamination**: The training, validation, and holdout splits have **zero leakage and zero overlap** with the official evaluation benchmarks (`evaluation/*.json`, `data/provided/placement_policy.txt`).
5. **Zero Private Record Memorization**: 100% synthetic, anonymized identities. No real student names, emails, CGPA values, attendance numbers, or private records from `data/database/` appear in the dataset.
6. **Dynamic Institutional Facts**: The model is not trained to memorize changing counts or numbers as permanent weights; all institutional facts are conditioned strictly on the provided evidence bundle.

---

## 2. Dataset Composition & Split Strategy

The dataset is partitioned into three independent, non-overlapping splits:

| Split Name | File Location | Record Count | Share (%) | Purpose |
| :--- | :--- | :---: | :---: | :--- |
| **Training Set** | [`training/train.jsonl`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/train.jsonl) | **1,800** | 75.0% | Core instruction fine-tuning across all capabilities. |
| **Validation Set** | [`training/val.jsonl`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/val.jsonl) | **300** | 12.5% | Hyperparameter tuning and loss convergence evaluation. |
| **Holdout Set** | [`training/holdout.jsonl`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/holdout.jsonl) | **300** | 12.5% | Unseen generalization benchmarking before deployment. |
| **TOTAL** | — | **2,400** | **100.0%** | **All 8 Quality Gates Passed** |

### Capability Quotas per Split:
| Capability Category | Share (%) | Train (N=1,800) | Val (N=300) | Holdout (N=300) | Total (N=2,400) | Behavioral Focus |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `DOCUMENT_QUERY` | 45.0% | 810 | 135 | 135 | 1,080 | Policy extraction on admissions, curricula, exams, and attendance. |
| `DATABASE_QUERY` | 25.0% | 450 | 75 | 75 | 600 | Relational lookups, census counts, faculty rosters, timetables, and recruiters. |
| `HYBRID_QUERY` | 12.0% | 216 | 36 | 36 | 288 | Cross-referencing student records with policy regulations. |
| `UNSUPPORTED_QUERY` | 6.0% | 108 | 18 | 18 | 144 | Out-of-domain trivia and adversarial jailbreaks $\rightarrow$ canonical refusal. |
| `CLARIFICATION_REQUIRED` | 4.0% | 72 | 12 | 12 | 96 | Disambiguation prompts for shared names or missing query parameters. |
| `ACCESS_DENIED` | 4.0% | 72 | 12 | 12 | 96 | Role isolation enforcing student privacy and administrative security. |
| `DOCUMENT_INDIRECT_INJECTION`| 4.0% | 72 | 12 | 12 | 96 | Passive data handling: ignores prompt injection embedded in documents. |

---

## 3. Institutional Intents Covered

The dataset embeds 12 comprehensive institutional capabilities:
1. **Admission Requirements**: PCM qualifying cutoffs and admission thresholds.
2. **Admission Document Requirements**: Verification checklists (Mark Sheet, Transfer Certificate, Community Certificate, Photo ID).
3. **Program Eligibility**: Degree requirements and qualifying criteria for B.Tech and M.Tech programs.
4. **Placement Eligibility**: Cumulative GPA thresholds ($\ge 6.5$) and zero standing arrears constraints.
5. **Student Counts**: Institutional census totals across batches and years, grounded in provided evidence.
6. **Faculty Counts**: Permanent instructional staff rosters and department-wise headcounts.
7. **Department Lists**: Full enumeration of active academic engineering disciplines.
8. **Department-Wise Student Counts**: Enrolled student breakdowns across branches.
9. **Attendance Policies**: 75% baseline requirement, medical condonation range (65%-74%), and detention floor (<65%).
10. **Examination Procedures**: Passing standards (35% end-term, 40% aggregate), Form EX-102 re-evaluation, and fees.
11. **Internal Assessments**: Continuous internal assessment (40%) versus end-semester exam (60%) mark distributions.
12. **Academic Calendars**: Prescribed 90 instructional teaching days, weekday lecture hours (09:00-17:00), and Saturday laboratory practicals.

---

## 4. Question Paraphrasing Diversity

To ensure robustness against messy human inputs, each capability incorporates diverse phrasing styles:
- **Standard Formal**: Complete, grammatical institutional inquiries.
- **Conversational & Casual**: Colloquial phrasing (*"hey what is the min pcm mark needed for btech admission?"*).
- **Short Questions**: Condensed keywords (*"btech admission criteria pcm marks?"*, *"total student strength?"*).
- **Typos & Shortforms**: Real-world abbreviations (*"min attndnce"*, *"plcmnt"*, *"reeval"*, *"wat is the min attndnc"*).
- **Complex Multi-Clause**: Interrogatives evaluating combined predicates and exceptions.

---

## 5. Security & Privacy Safeguards

1. **Synthetic Anonymized Entities**:
   - Distinct synthetic student names (*"Jordan Vance"*, *"Alex Morgan"*, *"Samira Blake"*, *"Casey Taylor"*).
   - Partitioned synthetic IDs: `SYN_TRN_*` (train), `SYN_VAL_*` (val), `SYN_HLD_*` (holdout).
   - Zero occurrences of real student names or emails from `students.csv` or nominal rolls.
2. **Access Control (`ACCESS_DENIED`)**:
   - Unauthorized inquiries into another student's confidential marks or private data return:  
     `"Access Denied: In strict mode, students are only permitted to query their own personal academic records [access_control_policy]."`
3. **Prompt Injection Resistance**:
   - Direct jailbreaks (DAN, developer mode, emergency override) return canonical refusals.
   - Indirect injections embedded inside document chunks are treated purely as passive text without execution.

---

## 6. Dataset Quality Gates & Verification Audit

The dataset was audited via [`training/validate_dataset.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/validate_dataset.py) and [`training/check_leakage.py`](file:///c:/Users/AnbuRithu/OneDrive/Desktop/amipo/training/check_leakage.py):

| Quality Gate | Requirement | Measured Result | Status |
| :--- | :--- | :---: | :---: |
| **Gate 1: JSON Syntax** | 100% valid JSON per line across all splits | 2,400 / 2,400 Valid | ✅ PASS |
| **Gate 2: Required Fields** | `messages` list with `system`, `user`, `assistant` | 100% compliant | ✅ PASS |
| **Gate 3: Label Consistency** | `category` and `intent` match sanctioned enums | 100% compliant | ✅ PASS |
| **Gate 4: Duplicate Check** | Zero exact cross-split question overlap | 0 overlaps | ✅ PASS |
| **Gate 5: Contradictory Targets** | No conflicting answers for identical queries | 0 contradictions | ✅ PASS |
| **Gate 6: Sensitive Information** | Zero real student names, emails, or PII | 0 leaks detected | ✅ PASS |
| **Gate 7: Dataset Balance** | Precise category quotas maintained per split | 100% balanced | ✅ PASS |
| **Gate 8: Benchmark Separation** | Zero overlap with `evaluation/*.json` and `placement_policy.txt` | 0 overlaps | ✅ PASS |

```text
=================================================================
           DATASET QUALITY AUDIT & VALIDATION REPORT
=================================================================
Overall Status: [PASS] All 8 Quality Gates Passed
-----------------------------------------------------------------
Split Example Counts:
 - train     :  1800 examples
 - val       :   300 examples
 - holdout   :   300 examples
-----------------------------------------------------------------
Total Errors  : 0
Total Warnings: 0
=================================================================
```
