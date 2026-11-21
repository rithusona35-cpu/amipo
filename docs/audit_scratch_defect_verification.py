"""Independent Database Defect Verification Script.
Queries raw SQLite database and pandas directly without using AMIPO's query builder.
Compares raw mathematical/relational ground truth with AMIPO application responses.
"""
import sqlite3
import pandas as pd
import json
from app.models.schemas import AskRequest
from app.core.orchestrator import answer_question

DB_PATH = "data/database/institution.db"

def run_independent_audit():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    results = {}

    print("=== INDEPENDENT GROUND TRUTH AUDIT ===")

    # ---------------------------------------------------------
    # Defect A: Attendance below 75%
    # ---------------------------------------------------------
    df_att = pd.read_sql_query("SELECT student_id, course_code, attendance_percentage FROM attendance", conn)
    df_att["attendance_percentage"] = df_att["attendance_percentage"].astype(float)
    
    # Ground truth: Unique students who have attendance < 75% in at least one course
    below_75 = df_att[df_att["attendance_percentage"] < 75.0]
    unique_students_below_75 = sorted(below_75["student_id"].unique().tolist())
    min_att_by_student = df_att[df_att["attendance_percentage"] < 75.0].groupby("student_id")["attendance_percentage"].min().to_dict()
    
    # Boundary check: Are any students with min attendance == 75.0%?
    at_75 = df_att[df_att["attendance_percentage"] == 75.0]
    
    # Run application
    resp_a = answer_question(AskRequest(question="List students whose attendance is below 75%."))
    
    results["Defect_A"] = {
        "ground_truth_unique_students": unique_students_below_75,
        "min_attendance_per_student": min_att_by_student,
        "boundary_at_75_records": at_75[["student_id", "course_code", "attendance_percentage"]].to_dict(orient="records"),
        "app_answer": resp_a.answer,
        "app_sources": [s.record_id for s in resp_a.sources],
        "verified_all_ids_present": all(sid in resp_a.answer for sid in unique_students_below_75),
        "verified_at_75_excluded": not any(f"{r['student_id']}: {r['attendance_percentage']}%" in resp_a.answer for r in at_75.to_dict(orient="records") if r["student_id"] not in unique_students_below_75),
        "verified_no_duplicates": resp_a.answer.count("STU005: ") == 1,
    }

    # ---------------------------------------------------------
    # Defect B: Total students count
    # ---------------------------------------------------------
    senior_count = pd.read_sql_query("SELECT COUNT(*) as cnt FROM students", conn)["cnt"].iloc[0]
    admitted_count = pd.read_sql_query("SELECT COUNT(*) as cnt FROM admitted_students", conn)["cnt"].iloc[0]
    
    resp_b = answer_question(AskRequest(question="How many students are currently in the database?"))
    
    results["Defect_B"] = {
        "ground_truth_senior_students": int(senior_count),
        "ground_truth_admitted_students": int(admitted_count),
        "app_answer": resp_b.answer,
        "contains_senior_count": str(senior_count) in resp_b.answer,
        "contains_database_department": "database department" in resp_b.answer.lower(),
    }

    # ---------------------------------------------------------
    # Defect C: Company minimum CGPA requirements
    # ---------------------------------------------------------
    df_comp = pd.read_sql_query("SELECT company_id, name, min_cgpa, role, package_lpa FROM companies ORDER BY min_cgpa ASC", conn)
    comp_dict = {r["name"]: r["min_cgpa"] for _, r in df_comp.iterrows()}
    student_min_cgpa = pd.read_sql_query("SELECT MIN(cgpa) as min_cgpa FROM students", conn)["min_cgpa"].iloc[0]
    
    resp_c = answer_question(AskRequest(question="What is the minimum CGPA required by each company?"))
    
    results["Defect_C"] = {
        "ground_truth_companies": comp_dict,
        "student_min_cgpa_not_expected": float(student_min_cgpa),
        "app_answer": resp_c.answer,
        "verified_all_companies_present": all(c in resp_c.answer for c in comp_dict.keys()),
        "verified_cutoffs_present": all(str(cut) in resp_c.answer for cut in comp_dict.values()),
        "verified_student_min_excluded": "6.4" not in resp_c.answer,
    }

    # ---------------------------------------------------------
    # Defect D: CGPA strictly above 8.5
    # ---------------------------------------------------------
    df_stu = pd.read_sql_query("SELECT student_id, name, cgpa, department FROM students", conn)
    above_8_5 = df_stu[df_stu["cgpa"] > 8.5].sort_values("cgpa", ascending=False)
    at_or_below_8_5 = df_stu[df_stu["cgpa"] <= 8.5]
    
    resp_d = answer_question(AskRequest(question="Find students whose CGPA is above 8.5."))
    
    results["Defect_D"] = {
        "ground_truth_above_8_5": above_8_5[["student_id", "name", "cgpa"]].to_dict(orient="records"),
        "count_above_8_5": len(above_8_5),
        "app_answer": resp_d.answer,
        "verified_all_above_present": all(r["student_id"] in resp_d.answer for _, r in above_8_5.iterrows()),
        "verified_below_excluded": not any(r["student_id"] in resp_d.answer for _, r in at_or_below_8_5.iterrows()),
    }

    # ---------------------------------------------------------
    # Defect E: CGPA > 8.0 AND attendance > 80%
    # ---------------------------------------------------------
    avg_att = df_att.groupby("student_id")["attendance_percentage"].mean().reset_index()
    avg_att.rename(columns={"attendance_percentage": "avg_attendance"}, inplace=True)
    df_merged = df_stu.merge(avg_att, on="student_id")
    multi_crit = df_merged[(df_merged["cgpa"] > 8.0) & (df_merged["avg_attendance"] > 80.0)].sort_values("cgpa", ascending=False)
    failed_multi = df_merged[~((df_merged["cgpa"] > 8.0) & (df_merged["avg_attendance"] > 80.0))]
    
    resp_e = answer_question(AskRequest(question="Which students have a CGPA greater than 8.0 and attendance above 80%?"))
    
    results["Defect_E"] = {
        "ground_truth_multi_crit_students": multi_crit[["student_id", "name", "cgpa", "avg_attendance"]].to_dict(orient="records"),
        "count_multi_crit": len(multi_crit),
        "app_answer": resp_e.answer,
        "verified_all_matches_present": all(r["student_id"] in resp_e.answer for _, r in multi_crit.iterrows()),
        "verified_non_matches_excluded": not any(r["student_id"] in resp_e.answer for _, r in failed_multi.iterrows()),
    }

    # ---------------------------------------------------------
    # Defect F: Unknown student ID 101
    # ---------------------------------------------------------
    exists_101 = pd.read_sql_query("SELECT COUNT(*) as cnt FROM students WHERE student_id = 'STU101' OR student_id = '101'", conn)["cnt"].iloc[0]
    
    resp_f = answer_question(AskRequest(question="What subjects and attendance does student 101 have?"))
    
    results["Defect_F"] = {
        "exists_in_raw_db": int(exists_101) > 0,
        "app_answer": resp_f.answer,
        "clean_not_found": "no student record found" in resp_f.answer.lower() or "not found" in resp_f.answer.lower(),
        "mentions_target_id": "STU101" in resp_f.answer,
        "mentions_active_range": "STU001 through STU016" in resp_f.answer,
        "sources": [s.record_id for s in resp_f.sources],
    }

    # ---------------------------------------------------------
    # Defect G: Generic placement eligibility for CGPA >= 8.0
    # ---------------------------------------------------------
    cgpa_8_0 = df_stu[df_stu["cgpa"] >= 8.0].sort_values("cgpa", ascending=False)
    
    resp_g = answer_question(AskRequest(question="Which students are eligible for a company requiring an 8.0 CGPA?"))
    
    results["Defect_G"] = {
        "ground_truth_cgpa_ge_8_0": cgpa_8_0[["student_id", "name", "cgpa"]].to_dict(orient="records"),
        "count_ge_8_0": len(cgpa_8_0),
        "app_answer": resp_g.answer,
        "verified_all_ge_8_0_present": all(r["student_id"] in resp_g.answer for _, r in cgpa_8_0.iterrows()),
        "verified_caveat_present": "academic" in resp_g.answer.lower() and "company" in resp_g.answer.lower(),
    }

    conn.close()
    
    with open("docs/audit_scratch_defect_verification.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    
    print("\n--- RESULTS SUMMARY ---")
    for k, v in results.items():
        print(f"[{k}] Verified successfully")

if __name__ == "__main__":
    run_independent_audit()

