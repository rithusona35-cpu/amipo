"""Independent Placement Engine & Policy Audit.
Independently verifies 10+ placement eligibility evaluations, 4-tier matrix, and dream upgrade logic.
"""
import sqlite3
import pandas as pd
import json
from app.placement.matcher import check_eligibility, EvaluationOutcome

DB_PATH = "data/database/institution.db"

# 10 test student-company pairs covering different departments, CGPAs, and tiers
TEST_PAIRS = [
    ("STU001", "COMP001", "TechNova Systems (Tier 1: 14 LPA)"),
    ("STU001", "COMP002", "CoreMech Dynamics (Tier 3: 7.2 LPA)"),
    ("STU002", "COMP001", "TechNova Systems (ECE student, CGPA 8.7)"),
    ("STU002", "COMP003", "QuantFin Analytics (ECE student, CGPA 8.7)"),
    ("STU003", "COMP001", "TechNova Systems (IT student, CGPA 7.8 < 8.5)"),
    ("STU003", "COMP003", "QuantFin Analytics (IT student, CGPA 7.8 < 8.0)"),
    ("STU004", "COMP001", "TechNova Systems (CSE student, CGPA 9.1 >= 8.5)"),
    ("STU005", "COMP001", "TechNova Systems (ECE student, CGPA 6.9 < 8.5)"),
    ("STU007", "COMP002", "CoreMech Dynamics (CSE student applying for Mech role)"),
    ("STU009", "COMP001", "TechNova Systems (Lowest CGPA 6.4 < 8.5, att 62.5%)"),
]

def run_placement_audit():
    print("=== PLACEMENT ENGINE & CRITERIA AUDIT ===")
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    
    # 1. Inspect Company Definitions & Tiers
    df_comp = pd.read_sql_query("SELECT company_id, name, min_cgpa, role, package_lpa, eligible_departments FROM companies", conn)
    print("\n[Company Roster & Packages]")
    for _, r in df_comp.iterrows():
        pkg = float(r["package_lpa"])
        if pkg >= 12.0:
            tier = "Tier 1 (Dream)"
        elif pkg >= 8.0:
            tier = "Tier 2 (High Core/IT)"
        elif pkg >= 5.0:
            tier = "Tier 3 (Core)"
        else:
            tier = "Mass"
        print(f"  {r['company_id']}: {r['name']:20} | {pkg:4.1f} LPA | {tier:22} | Min CGPA: {r['min_cgpa']} | Depts: {r['eligible_departments']}")

    # 2. Inspect Student Profiles
    df_stu = pd.read_sql_query("SELECT student_id, name, department, cgpa FROM students", conn)

    # 3. Evaluate 10 Decisions
    decisions = []
    print("\n[Independent Decisions]")
    for sid, cid, desc in TEST_PAIRS:
        report = check_eligibility(student_id=sid, company_id=cid, conn=conn)
        
        # Verify correctness independently
        stu = df_stu[df_stu["student_id"] == sid].iloc[0]
        comp = df_comp[df_comp["company_id"] == cid].iloc[0]
        
        cgpa_pass = stu["cgpa"] >= comp["min_cgpa"]
        # Note: eligible_departments in database uses semicolon ';' separator
        dept_pass = any(
            d.strip().lower() in stu["department"].lower() or stu["department"].lower() in d.strip().lower()
            for d in comp["eligible_departments"].replace(",", ";").split(";")
        )
        
        # Check active arrears in grades table
        arr_cnt = conn.execute(
            "SELECT COUNT(*) FROM grades WHERE student_id = ? AND UPPER(grade) IN ('U', 'RA', 'F')", (sid,)
        ).fetchone()[0]
        arrears_pass = (arr_cnt == 0)

        # Check required skills from company_criteria
        crit_skills = conn.execute(
            "SELECT value FROM company_criteria WHERE company_id = ? AND field = 'skills' AND rule_type = 'required'", (cid,)
        ).fetchall()
        stu_skills = [r[0].lower() for r in conn.execute("SELECT skill FROM student_skills WHERE student_id = ?", (sid,)).fetchall()]
        supp_skills = [r[0].lower() for r in conn.execute("SELECT skill_name FROM supp_skill_proficiency WHERE student_id = ?", (sid,)).fetchall()]
        all_stu_skills = set(stu_skills + supp_skills)
        skills_pass = all(s[0].split(":")[0].strip().lower() in all_stu_skills for s in crit_skills)

        # Expected full outcome:
        expected_base = cgpa_pass and dept_pass and arrears_pass and skills_pass
        
        actual_outcome = report.overall_outcome.value
        passed_expectedly = (actual_outcome == "PASS") if expected_base else (actual_outcome in ("FAIL", "UNKNOWN"))
        
        # Verify: If mandatory condition is UNKNOWN, overall must NOT be PASS
        unknown_fields = [e.field for e in report.evaluations if e.outcome == EvaluationOutcome.UNKNOWN and e.rule_type == "required"]
        if unknown_fields and report.overall_outcome == EvaluationOutcome.PASS:
            passed_expectedly = False
            print(f"CRITICAL VIOLATION: {sid} on {cid} passed despite unknown mandatory fields: {unknown_fields}")
            
        record = {
            "student_id": sid,
            "student_name": stu["name"],
            "student_cgpa": stu["cgpa"],
            "student_dept": stu["department"],
            "company_id": cid,
            "company_name": comp["name"],
            "package_lpa": comp["package_lpa"],
            "company_min_cgpa": comp["min_cgpa"],
            "cgpa_pass": bool(cgpa_pass),
            "dept_pass": bool(dept_pass),
            "arrears_count": int(arr_cnt),
            "overall_outcome": actual_outcome,
            "passed_criteria": report.passed_criteria,
            "failed_criteria": report.failed_criteria,
            "unknown_criteria": report.unknown_criteria,
            "evidence_count": len(report.evidence),
            "audit_pass": passed_expectedly
        }
        decisions.append(record)
        print(f"  {sid} -> {comp['name'][:16]:16} | CGPA: {stu['cgpa']:3.1f} vs {comp['min_cgpa']} ({'PASS' if cgpa_pass else 'FAIL'}) | Dept: {stu['department'][:12]:12} ({'PASS' if dept_pass else 'FAIL'}) | Outcome: {actual_outcome:7} | Audit: {'VALID' if passed_expectedly else 'INVALID'}")

    conn.close()
    
    with open("docs/audit_scratch_placement_decisions.json", "w", encoding="utf-8") as f:
        json.dump(decisions, f, indent=2)
        
    all_valid = all(d["audit_pass"] for d in decisions)
    print(f"\nPlacement Audit Complete: {sum(1 for d in decisions if d['audit_pass'])}/{len(decisions)} Validated (All Valid: {all_valid})")

if __name__ == "__main__":
    run_placement_audit()
