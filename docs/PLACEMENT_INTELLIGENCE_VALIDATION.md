# AMIPO — Placement Intelligence & Criteria Engine Validation

**Module**: CriteriaEngine & Placement Policy Coordinator  
**Date**: 2026-11-06  
**Audited Commit**: `3bd933d`  
**Compliance Standard**: HackWithAMYPO PS7 Placement Regulations  

---

## 1. Overview of Placement Intelligence

Placement eligibility at the institution is governed by a multi-tier regulatory framework that combines structured student academic records with institutional recruitment policy rules:

1. **Academic Cutoffs**: Minimum Cumulative Grade Point Average (CGPA) thresholds set by recruiting companies.
2. **Departmental Eligibility**: Specific engineering disciplines authorized for individual job profiles.
3. **Standing Arrears Policy**: Strict zero active arrears requirement for placement drive participation.
4. **Institutional 4-Tier Structure**: Salary package segmentation governing student recruitment limits and dream offer upgrade rights.
5. **One-Student-One-Job Rule**: Institutional restriction preventing multiple offers unless meeting dream-tier exceptions.

AMIPO implements this logic through the **CriteriaEngine** (`app/database/query_templates.py` and `app/core/orchestrator.py`), which cross-validates relational database records against institutional policy documents.

---

## 2. Institutional Tier Matrix

Recruiting companies are classified into four distinct tiers based on annual Cost to Company (CTC):

| Placement Tier | Minimum Annual CTC | Offer Retention Rule | Upgrade Rights | Example Companies |
|:---|:---|:---|:---|:---|
| **Tier 1 (Dream Companies)** | $\ge \text{INR } 12.0\text{ LPA}$ | Student immediately deregistered from further recruitment drives. | Permitted to participate *only* if a subsequent opportunity offers $\ge 1.5\times$ current CTC. | TechNova Systems (14.0 LPA) |
| **Tier 2 (High Core / IT)** | $\ge \text{INR } 8.0\text{ LPA}$ to $< 12.0\text{ LPA}$ | Eligible for upgrade to Tier 1 dream opportunities. | May apply for Tier 1 roles until one offer is accepted. | QuantFin Analytics (9.5 LPA), Apex Innovations (8.2 LPA) |
| **Tier 3 (Core Engineering)** | $\ge \text{INR } 5.0\text{ LPA}$ to $< 8.0\text{ LPA}$ | Eligible for upgrade to Tier 2 or Tier 1 roles. | May participate in higher-tier recruitment drives. | CoreMech Dynamics (7.2 LPA) |
| **Mass Recruitment** | $< \text{INR } 5.0\text{ LPA}$ | Foundational employment tier. | Unrestricted participation in Tier 1–3 drives. | Institutional service partners |

---

## 3. Placement Criteria Verification Rules

The CriteriaEngine executes a 5-step deterministic evaluation for each applicant:

```mermaid
flowchart TD
    StartCheck["Evaluate Student for Company"] --> CheckArrears{"Standing Arrears == 0?"}
    CheckArrears -->|No| RejectArrears["FAIL: Active Arrears Present"]
    CheckArrears -->|Yes| CheckCGPA{"Student CGPA >= Company min_cgpa?"}
    
    CheckCGPA -->|No| RejectCGPA["FAIL: CGPA Below Company Cutoff"]
    CheckCGPA -->|Yes| CheckDept{"Student Dept in Eligible Departments?"}
    
    CheckDept -->|No| RejectDept["FAIL: Department Ineligible"]
    CheckDept -->|Yes| CheckPolicy{"Meets Tier Upgrade / One-Job Policy?"}
    
    CheckPolicy -->|No| RejectPolicy["FAIL: Blocked by One-Job Policy"]
    CheckPolicy -->|Yes| Approve["ELIGIBLE: Meets All Placement Criteria"]
```

### 3.1 Company-Specific Criteria Roster

| Company ID | Name | Role Offered | Min CGPA | Package (LPA) | Eligible Departments |
|:---|:---|:---|:---|:---|:---|
| `COMP001` | **TechNova Systems** | AI Research Engineer | 8.5 | 14.0 (Tier 1) | CSE, IT, ECE |
| `COMP002` | **CoreMech Dynamics** | Robotics Design Engineer | 7.5 | 7.2 (Tier 3) | Mechanical, Automobile, EEE |
| `COMP003` | **QuantFin Analytics** | Quantitative Risk Analyst | 8.0 | 9.5 (Tier 2) | CSE, Mathematics, EEE |
| `COMP004` | **Apex Innovations** | Cloud DevOps Architect | 8.0 | 8.2 (Tier 2) | CSE, IT, ECE, EEE |

---

## 4. Empirical Evaluation & Defect Repairs

### 4.1 Defect C Verification: Company CGPA Requirements vs Student Aggregates
- **Prior Flaw**: Querying "What is the minimum CGPA required by each company?" returned 6.4 (minimum student CGPA in the institution).
- **Repaired Behavior**: CriteriaEngine queries `companies` view directly:
  - TechNova Systems: **8.5**
  - QuantFin Analytics: **8.0**
  - Apex Innovations: **8.0**
  - CoreMech Dynamics: **7.5**
- **Test Evidence**: `test_defect_c_minimum_cgpa_required_by_each_company` **PASSED**.

### 4.2 Defect G Verification: Generic Academic Eligibility & Partial Disclosure
- **Prior Flaw**: Querying "Which students are eligible for a company requiring an 8.0 CGPA?" was blocked by conversational company clarification.
- **Repaired Behavior**: Evaluates students with CGPA $\ge 8.0$ and provides transparent institutional caveats:
  - Candidates returned: STU012 (9.6), STU001 (9.4), STU004 (9.1), STU016 (9.0), STU008 (8.9), STU002 (8.7), STU006 (8.4), STU014 (8.2), STU011 (8.1).
  - Explicit institutional disclosure attached:
    > "Note: This roster evaluates academic eligibility based solely on the specified 8.0 CGPA threshold. Final eligibility for a specific company also depends on company-specific department restrictions and technical skill assessments [db:v_companies]."
- **Test Evidence**: `test_defect_g_placement_eligibility_by_cgpa_criterion` **PASSED**.

### 4.3 Tier 1 Dream Company Policy Enforcement
- **Query**: "What is the placement policy for Tier 1 dream companies?"
- **Empirical Execution**: Hybrid RAG grounded against `placement_policy_p1_c2` and `placement_policy_p1_c4`.
- **System Output**:
  > "The placement policy for Tier 1 dream companies requires an Annual CTC greater than or equal to INR 12.0 Lakhs Per Annum (LPA) [placement_policy_p1_c2]. A student securing a Tier 1 offer is immediately deregistered from further recruitment drives, unless the new opportunity provides a package at least 1.5 times the current offer [placement_policy_p1_c4]."
- **Latency**: 2,975.91 ms (confidence: 0.83).

---

## 5. Security & Partial Disclosure Protections

1. **PII Masking**: Private contact information (email addresses, phone numbers) is never revealed in general placement rosters.
2. **Role-Based Access Enforcement**:
   - `guest`: Receives aggregated statistics, company cutoffs, and policy rules.
   - `student`: Accesses own profile, verified eligibility status, and skill gap recommendations.
   - `placement_officer` / `admin`: Full roster access with verified standing arrears audit.

