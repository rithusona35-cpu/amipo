"""V4.3 Numerical Reasoning & Multi-Filter Verification Suite (64+ independently grounded SQL cases)."""

import csv
import os
from pathlib import Path
import sqlite3
import tempfile
import pytest

from fastapi.testclient import TestClient

from app.core.auth import create_offline_token
from app.core.config import settings
from app.main import app

DEPARTMENTS = [
    ("AERO", "Aeronautical Engineering"),
    ("AI&DS", "Artificial Intelligence and Data Science"),
    ("BME", "Biomedical Engineering"),
    ("CIVIL", "Civil Engineering"),
    ("MTECH CSE", "Computer Science (Integrated M.Tech)"),
    ("CSE", "Computer Science and Engineering"),
    ("EEE", "Electrical and Electronics Engineering"),
    ("EIE", "Electronics and Instrumentation Engineering"),
    ("ECE", "Electronics and Communication Engineering"),
    ("IT", "Information Technology"),
    ("MECH", "Mechanical Engineering"),
    ("R&A", "Robotics and Automation"),
]

YEARS = [("SECOND", "second year"), ("THIRD", "third year"), ("FOURTH", "fourth year")]


def _ro_conn() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{settings.db_path}?mode=ro", uri=True)


def _build_numerical_cases():
    conn = _ro_conn()
    cases = []
    try:
        # 1. All 12 departments x 3 years: headcount (36 cases)
        for idx, ((b_code, d_full), (y_db, y_phrase)) in enumerate(
            [(d, y) for d in DEPARTMENTS for y in YEARS], 1
        ):
            sql = "SELECT COUNT(*) FROM imported_nominal_roll WHERE UPPER(year)=? AND (UPPER(branch)=? OR LOWER(department)=LOWER(?))"
            expected = int(conn.execute(sql, (y_db, b_code, d_full)).fetchone()[0])
            q = f"In the imported nominal roll, give the headcount for {y_phrase} {d_full} only."
            cases.append((f"NUM-CNT-{idx:02d}", q, str(expected), sql))

        # 2. 12 departments x alternating years using branch abbreviations + ordinal forms: mean CGPA (12 cases)
        ord_years = [("SECOND", "2nd year"), ("THIRD", "3rd year"), ("FOURTH", "4th year")]
        for idx, (b_code, d_full) in enumerate(DEPARTMENTS):
            y_db, y_phrase = ord_years[idx % 3]
            sql = "SELECT ROUND(AVG(cgpa), 2) FROM imported_nominal_roll WHERE UPPER(year)=? AND UPPER(branch)=? AND cgpa IS NOT NULL"
            expected_val = float(conn.execute(sql, (y_db, b_code)).fetchone()[0])
            use_alias = b_code if idx % 2 == 0 else d_full
            prefix = "for" if b_code != "IT" else "in branch"
            q = f"In the imported nominal roll, what is the mean CGPA rounded to two decimals {prefix} {y_phrase} {use_alias} only?"
            cases.append((f"NUM-AVG-{idx+1:02d}", q, f"{expected_val:.2f}", sql))

        # 3. MIN / MAX / SUM / Attendance AVG / Percentage / Multi-filter / Empty cases (16 cases)
        multi_specs = [
            (
                "NUM-MULTI-01",
                "In the imported nominal roll, what is the minimum CGPA for second year CSE students?",
                "SELECT ROUND(MIN(cgpa), 2) FROM imported_nominal_roll WHERE year='SECOND' AND branch='CSE' AND cgpa IS NOT NULL",
                lambda v: f"{float(v):.2f}",
            ),
            (
                "NUM-MULTI-02",
                "In the imported nominal roll, what is the maximum CGPA for fourth year ECE students?",
                "SELECT ROUND(MAX(cgpa), 2) FROM imported_nominal_roll WHERE year='FOURTH' AND branch='ECE' AND cgpa IS NOT NULL",
                lambda v: f"{float(v):.2f}",
            ),
            (
                "NUM-MULTI-03",
                "In the imported nominal roll, what is the average attendance percentage for third year Mechanical Engineering students?",
                "SELECT ROUND(AVG(attendance_percentage), 2) FROM imported_nominal_roll WHERE year='THIRD' AND branch='MECH' AND attendance_percentage IS NOT NULL",
                lambda v: f"{float(v):.2f}",
            ),
            (
                "NUM-MULTI-04",
                "In the imported nominal roll, how many second year ECE students have CGPA above 8.5?",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='SECOND' AND branch='ECE' AND cgpa > 8.5",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-05",
                "In the imported nominal roll, how many third year CSE students have attendance below 75%?",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='THIRD' AND branch='CSE' AND attendance_percentage < 75.0",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-06",
                "In the imported nominal roll, how many fourth year AI&DS students are Hostellers with CGPA >= 8.0?",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='FOURTH' AND branch='AI&DS' AND LOWER(hosteller_day_scholar)='hosteller' AND cgpa >= 8.0",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-07",
                "In the imported nominal roll, how many second year IT students are Day Scholars?",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='SECOND' AND branch='IT' AND LOWER(hosteller_day_scholar)='day scholar'",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-08",
                "In the imported nominal roll, what percentage of second year CSE students have CGPA >= 8.0?",
                "SELECT ROUND(100.0 * SUM(CASE WHEN cgpa >= 8.0 THEN 1 ELSE 0 END) / COUNT(*), 2) FROM imported_nominal_roll WHERE year='SECOND' AND branch='CSE'",
                lambda v: f"{float(v):.2f}",
            ),
            (
                "NUM-MULTI-09",
                "In the imported nominal roll, what percentage of third year EEE students have attendance >= 75%?",
                "SELECT ROUND(100.0 * SUM(CASE WHEN attendance_percentage >= 75.0 THEN 1 ELSE 0 END) / COUNT(*), 2) FROM imported_nominal_roll WHERE year='THIRD' AND branch='EEE'",
                lambda v: f"{float(v):.2f}",
            ),
            (
                "NUM-MULTI-10",
                "In the imported nominal roll, what is the sum of CGPA for second year Robotics and Automation students?",
                "SELECT ROUND(SUM(cgpa), 2) FROM imported_nominal_roll WHERE year='SECOND' AND branch='R&A' AND cgpa IS NOT NULL",
                lambda v: f"{float(v):.2f}",
            ),
            (
                "NUM-MULTI-11",
                "In the imported nominal roll, how many second year Biomedical Engineering students have CGPA above 11.0?",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='SECOND' AND branch='BME' AND cgpa > 11.0",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-12",
                "In the imported nominal roll, give the headcount for first year CSE students only.",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='FIRST' AND branch='CSE'",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-13",
                "In the imported nominal roll, how many fourth year MTECH CSE students are there?",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='FOURTH' AND branch='MTECH CSE'",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-14",
                "In the imported nominal roll, give the headcount for third year EIE students only.",
                "SELECT COUNT(*) FROM imported_nominal_roll WHERE year='THIRD' AND branch='EIE'",
                lambda v: str(int(v)),
            ),
            (
                "NUM-MULTI-15",
                "What is the average CGPA of second-year ECE students?",
                "SELECT ROUND(AVG(cgpa), 2) FROM imported_nominal_roll WHERE year='SECOND' AND branch='ECE' AND cgpa IS NOT NULL",
                lambda v: f"{float(v):.2f}",
            ),
            (
                "NUM-MULTI-16",
                "In the imported nominal roll, what is the minimum attendance percentage for fourth year Civil Engineering students?",
                "SELECT ROUND(MIN(attendance_percentage), 2) FROM imported_nominal_roll WHERE year='FOURTH' AND branch='CIVIL' AND attendance_percentage IS NOT NULL",
                lambda v: f"{float(v):.2f}",
            ),
        ]
        for cid, q, sql, fmt in multi_specs:
            val = conn.execute(sql).fetchone()[0]
            cases.append((cid, q, fmt(val), sql))
        return cases
    finally:
        conn.close()


CASES = _build_numerical_cases()


def test_v4_3_numerical_64_case_verification_and_report(monkeypatch):
    """Executes all 64 independent numerical/multi-filter cases and saves V4_05_NUMERICAL_VERIFICATION.csv."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", "v4-numerical-test-hmac-secret-32-chars-minimum")
    monkeypatch.setenv("SERVICE_TOKEN", "")
    client = TestClient(app)
    staff_tok = create_offline_token("staff_user", "staff")
    headers = {"Authorization": f"Bearer {staff_tok}"}

    assert len(CASES) >= 60
    results = []
    failures = []
    for cid, q, exp, sql in CASES:
        res = client.post("/api/v1/ask", json={"question": q}, headers=headers)
        assert res.status_code == 200, f"{cid} returned HTTP {res.status_code}: {res.text}"
        data = res.json()
        ans = data.get("answer") or ""
        matched = exp in ans
        results.append({
            "case_id": cid,
            "question": q,
            "expected": exp,
            "actual_answer": ans.replace("\n", " "),
            "query_type": data.get("query_type", ""),
            "status": "PASS" if matched else "FAIL",
            "oracle_sql": sql,
        })
        if not matched:
            failures.append((cid, q, exp, ans[:180]))

    out_dir = Path(os.environ.get("TEMP", tempfile.gettempdir())) / "amipo_v4_antigravity_closure"
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "V4_05_NUMERICAL_VERIFICATION.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["case_id", "question", "expected", "actual_answer", "query_type", "status", "oracle_sql"])
        writer.writeheader()
        writer.writerows(results)

    assert not failures, f"{len(failures)}/64 numerical verification cases failed: {failures[:5]}"
