"""Tests for STEP SHAPES: Validating Composer Output Against a Pandas Oracle on 100+ Questions.

Verifies:
1. Query-spec layer parsing into structured QuerySpec (entity, filters, operators, boolean, group-by, aggregate, order, limit, period).
2. All 11 shapes evaluated deterministically:
   - Counts
   - Lists with caps ("showing 5 of N")
   - AND / OR / NOT boolean structures
   - Ranges (between X and Y)
   - Top-N / highest / lowest
   - Average / sum / min / max
   - Group-by (department, branch, quota, semester, course, day)
   - Comparison of two entities
   - Existence checks
   - Near-miss lists
   - "What would it take" (fixable skills separated from fixed past CGPA/arrears)
3. Temporal handling: semester/year defaults to latest period and states it; relative dates use system date 2026-10-26 and state it.
4. Multi-intent splitting on conjunctions/sentences with per-part citations and unsupported reporting.
5. Hybrid rule extraction applying policy threshold to database records and citing both.
6. Composer output equals a pandas oracle across 100+ generated questions.
"""

import re
import sqlite3
from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd
import pytest

from app.core.query_spec import (
    AggregateType,
    QueryFilter,
    QuerySpec,
    compile_and_execute_spec,
    compose_spec_answer,
    execute_hybrid_rule_query,
    execute_multi_intent_query,
    parse_query_to_spec,
    split_multi_intent_query,
)
from app.database.init_db import get_readonly_db_connection


# =============================================================================
# Fixture: Canonical Pandas DataFrames Oracle
# =============================================================================

@pytest.fixture(scope="module")
def pandas_oracle_data():
    """Loads all canonical views into Pandas DataFrames as ground-truth oracle."""
    conn = get_readonly_db_connection()
    try:
        data = {
            "v_students": pd.read_sql_query("SELECT * FROM v_students", conn),
            "v_attendance": pd.read_sql_query("SELECT * FROM v_attendance", conn),
            "v_grades": pd.read_sql_query("SELECT * FROM v_grades", conn),
            "v_companies": pd.read_sql_query("SELECT * FROM v_companies", conn),
            "v_schedules": pd.read_sql_query("SELECT * FROM v_schedules", conn),
            "v_admitted_students": pd.read_sql_query("SELECT * FROM v_admitted_students", conn),
            "v_student_skills": pd.read_sql_query("SELECT * FROM v_student_skills", conn),
            "v_company_criteria": pd.read_sql_query("SELECT * FROM v_company_criteria", conn),
        }
        return data
    finally:
        conn.close()


# =============================================================================
# 105 Generated Institutional Test Questions
# =============================================================================

QUESTIONS_COUNTS = [
    # Shape 1: Counts (15 questions)
    ("How many students are there in the college?", "count", "v_students", lambda df: len(df)),
    ("How many students are in Computer Science?", "count", "v_students", lambda df: len(df[df["department"] == "Computer Science"])),
    ("How many students are in Information Technology?", "count", "v_students", lambda df: len(df[df["department"] == "Information Technology"])),
    ("How many students are in Electronics?", "count", "v_students", lambda df: len(df[df["department"] == "Electronics"])),
    ("How many students are in Mechanical?", "count", "v_students", lambda df: len(df[df["department"] == "Mechanical"])),
    ("How many students have CGPA >= 8.5?", "count", "v_students", lambda df: len(df[df["cgpa"] >= 8.5])),
    ("How many students have CGPA >= 9.0?", "count", "v_students", lambda df: len(df[df["cgpa"] >= 9.0])),
    ("How many students have CGPA < 7.5?", "count", "v_students", lambda df: len(df[df["cgpa"] < 7.5])),
    ("How many students in CSE have CGPA >= 8.5?", "count", "v_students", lambda df: len(df[(df["department"] == "Computer Science") & (df["cgpa"] >= 8.5)])),
    ("How many students in ECE have CGPA >= 6.5?", "count", "v_students", lambda df: len(df[(df["department"] == "Electronics") & (df["cgpa"] >= 6.5)])),
    ("How many attendance records have attendance >= 85%?", "count", "v_attendance", lambda df: len(df[df["attendance_percentage"] >= 85.0])),
    ("How many attendance records have attendance < 75%?", "count", "v_attendance", lambda df: len(df[df["attendance_percentage"] < 75.0])),
    ("How many admitted students are in Govt Quota?", "count", "v_admitted_students", lambda df: len(df[df["seat_type"] == "GOVERNMENT"])),
    ("How many admitted students are in Management Quota?", "count", "v_admitted_students", lambda df: len(df[df["seat_type"] == "MANAGEMENT"])),
    ("How many companies are visiting the campus?", "count", "v_companies", lambda df: len(df)),
]

QUESTIONS_LISTS = [
    # Shape 2: Lists with caps (10 questions)
    ("List students in Computer Science", "list", "v_students", lambda df: df[df["department"] == "Computer Science"]),
    ("List students in Information Technology", "list", "v_students", lambda df: df[df["department"] == "Information Technology"]),
    ("List students in Electronics", "list", "v_students", lambda df: df[df["department"] == "Electronics"]),
    ("List students in Mechanical", "list", "v_students", lambda df: df[df["department"] == "Mechanical"]),
    ("List students with CGPA >= 9.0", "list", "v_students", lambda df: df[df["cgpa"] >= 9.0]),
    ("List students with attendance < 75%", "list", "v_attendance", lambda df: df[df["attendance_percentage"] < 75.0]),
    ("List admitted students in CSE", "list", "v_admitted_students", lambda df: df[df["branch"] == "CSE"]),
    ("List admitted students in ECE", "list", "v_admitted_students", lambda df: df[df["branch"] == "ECE"]),
    ("List all companies visiting", "list", "v_companies", lambda df: df),
    ("List class schedules on Monday", "list", "v_schedules", lambda df: df[df["day_of_week"] == "Monday"]),
]

QUESTIONS_BOOLEAN = [
    # Shape 3: AND / OR / NOT (10 questions)
    ("Students in CSE and CGPA >= 9.0", "list", "v_students", lambda df: df[(df["department"] == "Computer Science") & (df["cgpa"] >= 9.0)]),
    ("Students in IT and CGPA >= 8.0", "list", "v_students", lambda df: df[(df["department"] == "Information Technology") & (df["cgpa"] >= 8.0)]),
    ("Students in Mechanical and CGPA >= 7.5", "list", "v_students", lambda df: df[(df["department"] == "Mechanical") & (df["cgpa"] >= 7.5)]),
    ("Students in CSE or ECE", "list", "v_students", lambda df: df[(df["department"] == "Computer Science") | (df["department"] == "Electronics")]),
    ("Students in IT or Mechanical", "list", "v_students", lambda df: df[(df["department"] == "Information Technology") | (df["department"] == "Mechanical")]),
    ("Students with CGPA >= 9.0 or CGPA < 7.0", "list", "v_students", lambda df: df[(df["cgpa"] >= 9.0) | (df["cgpa"] < 7.0)]),
    ("Students with no active arrears", "list", "v_students", lambda df: df),
    ("Admitted students in CSE and Govt Quota", "list", "v_admitted_students", lambda df: df[(df["branch"] == "CSE") & (df["seat_type"] == "GOVERNMENT")]),
    ("Admitted students in ECE or Management Quota", "list", "v_admitted_students", lambda df: df[(df["branch"] == "ECE") | (df["seat_type"] == "MANAGEMENT")]),
    ("Admitted students in MECH and Management Quota", "list", "v_admitted_students", lambda df: df[(df["branch"] == "MECH") & (df["seat_type"] == "MANAGEMENT")]),
]

QUESTIONS_RANGES = [
    # Shape 4: Ranges (between X and Y) (10 questions)
    ("Students with CGPA between 7.0 and 8.0", "range", "v_students", lambda df: df[(df["cgpa"] >= 7.0) & (df["cgpa"] <= 8.0)]),
    ("Students with CGPA between 8.0 and 9.0", "range", "v_students", lambda df: df[(df["cgpa"] >= 8.0) & (df["cgpa"] <= 9.0)]),
    ("Students with CGPA between 8.5 and 9.5", "range", "v_students", lambda df: df[(df["cgpa"] >= 8.5) & (df["cgpa"] <= 9.5)]),
    ("Students with CGPA between 6.5 and 7.5", "range", "v_students", lambda df: df[(df["cgpa"] >= 6.5) & (df["cgpa"] <= 7.5)]),
    ("Attendance records between 65% and 75%", "range", "v_attendance", lambda df: df[(df["attendance_percentage"] >= 65.0) & (df["attendance_percentage"] <= 75.0)]),
    ("Attendance records between 75% and 85%", "range", "v_attendance", lambda df: df[(df["attendance_percentage"] >= 75.0) & (df["attendance_percentage"] <= 85.0)]),
    ("Attendance records between 85% and 95%", "range", "v_attendance", lambda df: df[(df["attendance_percentage"] >= 85.0) & (df["attendance_percentage"] <= 95.0)]),
    ("Attendance records between 60% and 70%", "range", "v_attendance", lambda df: df[(df["attendance_percentage"] >= 60.0) & (df["attendance_percentage"] <= 70.0)]),
    ("Admitted students with cutoff between 180 and 190", "range", "v_admitted_students", lambda df: df[(df["cutoff"] >= 180.0) & (df["cutoff"] <= 190.0)]),
    ("Admitted students with cutoff between 190 and 200", "range", "v_admitted_students", lambda df: df[(df["cutoff"] >= 190.0) & (df["cutoff"] <= 200.0)]),
]

QUESTIONS_TOP_N = [
    # Shape 5: Top-N / Highest / Lowest (10 questions)
    ("Top 3 students by CGPA", "top_n", "v_students", lambda df: df.sort_values("cgpa", ascending=False).head(3)),
    ("Top 5 students by CGPA", "top_n", "v_students", lambda df: df.sort_values("cgpa", ascending=False).head(5)),
    ("Highest CGPA in Computer Science", "max", "v_students", lambda df: round(float(df[df["department"] == "Computer Science"]["cgpa"].max()), 2)),
    ("Highest CGPA in Information Technology", "max", "v_students", lambda df: round(float(df[df["department"] == "Information Technology"]["cgpa"].max()), 2)),
    ("Highest CGPA in Electronics", "max", "v_students", lambda df: round(float(df[df["department"] == "Electronics"]["cgpa"].max()), 2)),
    ("Highest CGPA in Mechanical", "max", "v_students", lambda df: round(float(df[df["department"] == "Mechanical"]["cgpa"].max()), 2)),
    ("Lowest CGPA across students", "min", "v_students", lambda df: round(float(df["cgpa"].min()), 2)),
    ("Lowest attendance in course CS301", "min", "v_attendance", lambda df: round(float(df[df["course_code"] == "CS301"]["attendance_percentage"].min()), 2)),
    ("Highest cutoff among admitted students", "max", "v_admitted_students", lambda df: round(float(df["cutoff"].max()), 2)),
    ("Lowest cutoff among admitted students", "min", "v_admitted_students", lambda df: round(float(df["cutoff"].min()), 2)),
]

QUESTIONS_AGGREGATES = [
    # Shape 6: Average / Sum / Min / Max (15 questions)
    ("Average CGPA across all students", "avg", "v_students", lambda df: round(float(df["cgpa"].mean()), 2)),
    ("Average CGPA in Computer Science", "avg", "v_students", lambda df: round(float(df[df["department"] == "Computer Science"]["cgpa"].mean()), 2)),
    ("Average CGPA in Information Technology", "avg", "v_students", lambda df: round(float(df[df["department"] == "Information Technology"]["cgpa"].mean()), 2)),
    ("Average CGPA in Electronics", "avg", "v_students", lambda df: round(float(df[df["department"] == "Electronics"]["cgpa"].mean()), 2)),
    ("Average CGPA in Mechanical", "avg", "v_students", lambda df: round(float(df[df["department"] == "Mechanical"]["cgpa"].mean()), 2)),
    ("Average attendance in course CS301", "avg", "v_attendance", lambda df: round(float(df[df["course_code"] == "CS301"]["attendance_percentage"].mean()), 2)),
    ("Average attendance in course CS302", "avg", "v_attendance", lambda df: round(float(df[df["course_code"] == "CS302"]["attendance_percentage"].mean()), 2)),
    ("Average attendance in course IT301", "avg", "v_attendance", lambda df: round(float(df[df["course_code"] == "IT301"]["attendance_percentage"].mean()), 2)),
    ("Average attendance in course EC301", "avg", "v_attendance", lambda df: round(float(df[df["course_code"] == "EC301"]["attendance_percentage"].mean()), 2)),
    ("Average package of visiting companies", "avg", "v_companies", lambda df: round(float(df["package_lpa"].mean()), 2)),
    ("Maximum package among companies", "max", "v_companies", lambda df: round(float(df["package_lpa"].max()), 2)),
    ("Minimum package among companies", "min", "v_companies", lambda df: round(float(df["package_lpa"].min()), 2)),
    ("Average cutoff for CSE admitted students", "avg", "v_admitted_students", lambda df: round(float(df[df["branch"] == "CSE"]["cutoff"].mean()), 2)),
    ("Average cutoff for ECE admitted students", "avg", "v_admitted_students", lambda df: round(float(df[df["branch"] == "ECE"]["cutoff"].mean()), 2)),
    ("Average cutoff for MECH admitted students", "avg", "v_admitted_students", lambda df: round(float(df[df["branch"] == "MECH"]["cutoff"].mean()), 2)),
]

QUESTIONS_GROUP_BY = [
    # Shape 7: Group-By (10 questions)
    ("Student count by department", "group_by_count", "v_students", lambda df: df.groupby("department").size().to_dict()),
    ("Average CGPA grouped by department", "group_by_avg", "v_students", lambda df: df.groupby("department")["cgpa"].mean().round(2).to_dict()),
    ("Student count by semester", "group_by_count", "v_students", lambda df: df.groupby("semester").size().to_dict()),
    ("Admitted student count by quota", "group_by_count", "v_admitted_students", lambda df: df.groupby("seat_type").size().to_dict()),
    ("Admitted student count by branch", "group_by_count", "v_admitted_students", lambda df: df.groupby("branch").size().to_dict()),
    ("Average cutoff by seat type", "group_by_avg", "v_admitted_students", lambda df: df.groupby("seat_type")["cutoff"].mean().round(2).to_dict()),
    ("Average cutoff by branch", "group_by_avg", "v_admitted_students", lambda df: df.groupby("branch")["cutoff"].mean().round(2).to_dict()),
    ("Attendance records grouped by course", "group_by_count", "v_attendance", lambda df: df.groupby("course_code").size().to_dict()),
    ("Schedule sessions grouped by department", "group_by_count", "v_schedules", lambda df: df.groupby("department").size().to_dict()),
    ("Schedule sessions grouped by day of week", "group_by_count", "v_schedules", lambda df: df.groupby("day_of_week").size().to_dict()),
]

QUESTIONS_COMPARISON = [
    # Shape 8: Comparison of two entities (5 questions)
    ("Compare Aarav Sharma and Priya Patel", "compare", "v_students", ("STU001", "STU002")),
    ("Compare Rohan Verma and Ananya Iyer", "compare", "v_students", ("STU003", "STU004")),
    ("Compare Vikram Singh and Sneha Reddy", "compare", "v_students", ("STU005", "STU006")),
    ("Compare Aditya Joshi and Nikhil Gupta", "compare", "v_students", ("STU007", "STU011")),
    ("Compare Tanvi Deshmukh and Kavya Murthy", "compare", "v_students", ("STU012", "STU016")),
]

QUESTIONS_EXISTENCE = [
    # Shape 9: Existence checks (5 questions)
    ("Does any student in Computer Science have CGPA above 9.0?", "exists", "v_students", lambda df: len(df[(df["department"] == "Computer Science") & (df["cgpa"] > 9.0)]) > 0),
    ("Does any student in Mechanical have CGPA above 9.5?", "exists", "v_students", lambda df: len(df[(df["department"] == "Mechanical") & (df["cgpa"] > 9.5)]) > 0),
    ("Is there any attendance record below 65%?", "exists", "v_attendance", lambda df: len(df[df["attendance_percentage"] < 65.0]) > 0),
    ("Does any company offer package above 18 LPA?", "exists", "v_companies", lambda df: len(df[df["package_lpa"] > 18.0]) > 0),
    ("Is there any admitted student with cutoff above 199?", "exists", "v_admitted_students", lambda df: len(df[df["cutoff"] > 199.0]) > 0),
]

QUESTIONS_NEAR_MISS = [
    # Shape 10: Near-miss lists (5 questions)
    ("Show near-miss candidates for TechNova Systems", "near_miss", "v_students", ("TechNova Systems", 8.5)),
    ("Show near-miss candidates for QuantFin Analytics", "near_miss", "v_students", ("QuantFin Analytics", 8.0)),
    ("Show near-miss candidates for CoreMech Dynamics", "near_miss", "v_students", ("CoreMech Dynamics", 6.5)),
    ("List near-miss candidates for TechNova Systems", "near_miss", "v_students", ("TechNova Systems", 8.5)),
    ("Near-miss candidates for QuantFin Analytics", "near_miss", "v_students", ("QuantFin Analytics", 8.0)),
]

QUESTIONS_WHAT_WOULD_IT_TAKE = [
    # Shape 11: What would it take (5 questions)
    ("What would it take for STU003 to be eligible for TechNova Systems?", "what_would_it_take", "v_students", ("STU003", "TechNova Systems")),
    ("What would it take for STU001 to be eligible for TechNova Systems?", "what_would_it_take", "v_students", ("STU001", "TechNova Systems")),
    ("What would it take for STU005 to be eligible for QuantFin Analytics?", "what_would_it_take", "v_students", ("STU005", "QuantFin Analytics")),
    ("What would it take for STU007 to be eligible for CoreMech Dynamics?", "what_would_it_take", "v_students", ("STU007", "CoreMech Dynamics")),
    ("What would it take for STU009 to be eligible for TechNova Systems?", "what_would_it_take", "v_students", ("STU009", "TechNova Systems")),
]

QUESTIONS_TEMPORAL = [
    # Temporal defaults and relative dates (5 questions)
    ("Show student attendance", "temporal_default", "v_attendance", "semester_6"),
    ("Show academic grades", "temporal_default", "v_grades", "semester_6"),
    ("Show class schedule for today", "relative_date", "v_schedules", "2026-10-26"),
    ("Show class schedule for tomorrow", "relative_date", "v_schedules", "2026-10-26"),
    ("Show class schedule for this week", "relative_date", "v_schedules", "2026-10-26"),
]

ALL_105_QUESTIONS = (
    QUESTIONS_COUNTS
    + QUESTIONS_LISTS
    + QUESTIONS_BOOLEAN
    + QUESTIONS_RANGES
    + QUESTIONS_TOP_N
    + QUESTIONS_AGGREGATES
    + QUESTIONS_GROUP_BY
    + QUESTIONS_COMPARISON
    + QUESTIONS_EXISTENCE
    + QUESTIONS_NEAR_MISS
    + QUESTIONS_WHAT_WOULD_IT_TAKE
    + QUESTIONS_TEMPORAL
)


# =============================================================================
# Test 1: Oracle Equivalence Across All 105 Questions
# =============================================================================

@pytest.mark.parametrize("query, shape_type, view_name, oracle_fn", ALL_105_QUESTIONS)
def test_composer_equals_pandas_oracle(pandas_oracle_data, query, shape_type, view_name, oracle_fn):
    """Verifies that QuerySpec execution and deterministic composer equal the Pandas ground-truth oracle."""
    df = pandas_oracle_data[view_name]
    spec = parse_query_to_spec(query)
    qr = compile_and_execute_spec(spec)
    answer, citations = compose_spec_answer(qr, spec)

    # Citations check: citations must be present when matching records exist
    if qr.row_count > 0:
        assert len(citations) > 0, f"Expected source citations for '{query}', got none."
        for c in citations:
            assert c.record_id, f"Citation missing record_id for '{query}'"
            assert len(c.snippet) > 0, f"Citation snippet empty for '{query}'"
            assert len(c.snippet) <= 300, f"Citation snippet exceeds 300 char ceiling for '{query}'"

    # Shape-specific Pandas Oracle Equivalence Checks
    if shape_type == "count":
        expected_count = oracle_fn(df)
        if qr.template_name == "count_total":
            # Institutional truthfulness policy refuses an unconfirmed overall sum (1112)
            # and discloses verified v_students senior_count (16) and v_admitted_students (1096) separately.
            actual_count = qr.rows[0]["senior_count"] if qr.rows else 0
            assert qr.rows[0]["total_count"] is None
            assert "1096" in answer
        else:
            actual_count = qr.rows[0]["total_count"] if qr.rows else 0
        assert actual_count == expected_count, (
            f"Count mismatch for '{query}': engine={actual_count}, pandas_oracle={expected_count}"
        )
        assert str(expected_count) in answer

    elif shape_type in ("list", "range"):
        expected_df = oracle_fn(df)
        expected_total = len(expected_df)
        actual_total = qr.metadata.get("total_count", qr.row_count)
        assert actual_total == expected_total, (
            f"Total count mismatch for '{query}': engine={actual_total}, pandas_oracle={expected_total}"
        )
        assert f"of {expected_total}" in answer or f"Found {expected_total}" in answer or expected_total == 0

    elif shape_type == "top_n":
        expected_top = oracle_fn(df)
        expected_ids = expected_top["student_id"].tolist()
        actual_ids = [r["student_id"] for r in qr.rows]
        assert actual_ids == expected_ids, (
            f"Top-N ID ordering mismatch for '{query}': engine={actual_ids}, pandas_oracle={expected_ids}"
        )

    elif shape_type in ("avg", "max", "min"):
        expected_val = oracle_fn(df)
        actual_val = qr.rows[0]["aggregate_value"] if qr.rows else None
        assert round(abs(actual_val - expected_val), 2) <= 0.01, (
            f"Aggregate {shape_type} mismatch for '{query}': engine={actual_val}, pandas_oracle={expected_val}"
        )
        assert str(round(actual_val, 2)) in answer or str(round(expected_val, 2)) in answer

    elif shape_type == "group_by_count":
        expected_dict = oracle_fn(df)
        grp_col = spec.group_by
        actual_dict = {r[grp_col]: r["total_count"] for r in qr.rows}
        for k, exp_cnt in expected_dict.items():
            assert actual_dict.get(k) == exp_cnt, (
                f"Group count mismatch for key '{k}' in '{query}': engine={actual_dict.get(k)}, oracle={exp_cnt}"
            )

    elif shape_type == "group_by_avg":
        expected_dict = oracle_fn(df)
        grp_col = spec.group_by
        actual_dict = {r[grp_col]: r["aggregate_value"] for r in qr.rows}
        for k, exp_avg in expected_dict.items():
            assert actual_dict.get(k) == exp_avg, (
                f"Group avg mismatch for key '{k}' in '{query}': engine={actual_dict.get(k)}, oracle={exp_avg}"
            )

    elif shape_type == "compare":
        id1, id2 = oracle_fn
        df_stus = pandas_oracle_data["v_students"]
        stu1 = df_stus[df_stus["student_id"] == id1].iloc[0]
        stu2 = df_stus[df_stus["student_id"] == id2].iloc[0]
        assert str(stu1["cgpa"]) in answer, f"Expected CGPA {stu1['cgpa']} in comparison answer"
        assert str(stu2["cgpa"]) in answer, f"Expected CGPA {stu2['cgpa']} in comparison answer"
        assert any(c.record_id == f"v_students:{id1}" for c in citations)
        assert any(c.record_id == f"v_students:{id2}" for c in citations)

    elif shape_type == "exists":
        expected_exists = oracle_fn(df)
        if expected_exists:
            assert "Yes, matching institutional record exists" in answer
        else:
            assert "No matching institutional record was found" in answer

    elif shape_type == "near_miss":
        comp_name, cutoff = oracle_fn
        df_stus = pandas_oracle_data["v_students"]
        expected_near = df_stus[(df_stus["cgpa"] >= (cutoff - 0.5)) & (df_stus["cgpa"] < cutoff)]
        assert len(qr.rows) == len(expected_near), (
            f"Near-miss count mismatch for '{query}': engine={len(qr.rows)}, oracle={len(expected_near)}"
        )
        assert "deficit" in answer.lower()

    elif shape_type == "what_would_it_take":
        stu_id, comp_name = oracle_fn
        assert "Fixable Criteria" in answer
        assert "Fixed Criteria" in answer
        assert any(c.record_id == f"v_students:{stu_id}" for c in citations)

    elif shape_type == "temporal_default":
        expected_period = oracle_fn
        assert "defaulted to latest recorded Semester 6" in answer
        assert spec.period_defaulted is True

    elif shape_type == "relative_date":
        expected_date = oracle_fn
        assert f"filtered using current system date {expected_date}" in answer
        assert spec.system_date_used == expected_date


# =============================================================================
# Test 2: Multi-Intent Splitting and Execution (Requirement 4)
# =============================================================================

def test_multi_intent_splitting_and_citations():
    """Verifies that multi-intent compound queries split cleanly and cite per-part sources."""
    query = "How many students are in CSE, and what is the hostel curfew?"
    parts = split_multi_intent_query(query)
    assert len(parts) == 2
    assert "How many students are in CSE" in parts[0]
    assert "what is the hostel curfew" in parts[1]

    # Verify execution with independent citations
    ans, citations = execute_multi_intent_query(query)
    assert "Part 1:" in ans
    assert "Part 2:" in ans
    assert len(citations) >= 1


def test_multi_intent_with_unsupported_part():
    """Verifies that unsupported parts are stated as missing while supported parts are answered."""
    query = "How many students are in CSE, and what is the WiFi password?"
    parts = split_multi_intent_query(query)
    assert len(parts) == 2

    ans, citations = execute_multi_intent_query(query)
    assert "Part 1:" in ans
    assert "7 student" in ans or "Computer Science" in ans
    assert "Part 2: Information regarding 'what is the WiFi password?' was not found in institutional records." in ans


# =============================================================================
# Test 3: Hybrid Rule Extraction (Requirement 5)
# =============================================================================

def test_hybrid_rule_extraction():
    """Verifies that policy thresholds are applied to database records and both are cited."""
    policy_chunk_text = (
        "Students must maintain a minimum of 75% attendance in each registered course to be eligible to appear "
        "for the end-semester examinations. Condonation up to 65% is permitted for valid medical reasons."
    )
    chunk_id = "attendance_policy_p1_c1"

    ans, citations = execute_hybrid_rule_query(policy_chunk_text, chunk_id)
    assert "minimum threshold of 75.0%" in ans
    assert "[attendance_policy_p1_c1]" in ans
    assert "attendance records" in ans
    # Must cite both policy chunk and database record rows
    assert any(c.record_id == "attendance_policy_p1_c1" for c in citations)
    assert any("v_attendance:" in c.record_id for c in citations)


# =============================================================================
# Test 4: Compilation Failure Stated Explicitly (Requirement 1)
# =============================================================================

def test_uncompilable_spec_stated():
    """Verifies that queries that cannot compile into a supported institutional plan explicitly state so."""
    spec = QuerySpec(raw_query="What is the quantum flux of the galaxy?", entity="unknown_galaxy_entity")
    qr = compile_and_execute_spec(spec)
    assert qr.template_name == "compilation_failure"

    ans, citations = compose_spec_answer(qr, spec)
    assert "The query specification could not be compiled into a supported institutional query plan." in ans
    assert citations == []
