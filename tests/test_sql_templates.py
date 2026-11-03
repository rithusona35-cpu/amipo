"""Unit tests for whitelisted, parameterized SQL query templates."""

import sqlite3
import pytest

from app.database.init_db import get_db_connection
from app.database.query_templates import (
    query_company_eligibility_check,
    query_course_schedule,
    query_student_by_id,
    query_student_skill_gap,
    query_students_by_attendance_threshold,
    query_students_by_cgpa_threshold,
    query_students_eligible_for_company,
)


@pytest.fixture(scope="module")
def db_conn():
    """Provides a connection to the populated institutional database."""
    conn = get_db_connection("data/database/institution.db")
    yield conn
    conn.close()


# --------------------------------------------------------------------------
# Template 1 Tests: students_by_cgpa_threshold
# --------------------------------------------------------------------------
def test_students_by_cgpa_threshold_known_data(db_conn: sqlite3.Connection):
    """Verifies retrieval of students with CGPA >= 9.0."""
    result = query_students_by_cgpa_threshold(conn=db_conn, threshold=9.0, operator=">=")
    assert result.row_count == 4
    retrieved_ids = {r["student_id"] for r in result.rows}
    assert retrieved_ids == {"STU001", "STU004", "STU012", "STU016"}


def test_students_by_cgpa_threshold_with_department(db_conn: sqlite3.Connection):
    """Verifies department filtering alongside CGPA threshold."""
    result = query_students_by_cgpa_threshold(
        conn=db_conn, threshold=9.0, operator=">=", department="Information Technology"
    )
    assert result.row_count == 1
    assert result.rows[0]["student_id"] == "STU012"
    assert result.rows[0]["name"] == "Tanvi Deshmukh"


def test_students_by_cgpa_threshold_validation_errors(db_conn: sqlite3.Connection):
    """Verifies out-of-range CGPAs and invalid operators are rejected before SQL execution."""
    with pytest.raises(ValueError, match="CGPA must be between 0.0 and 10.0"):
        query_students_by_cgpa_threshold(conn=db_conn, threshold=12.5)

    with pytest.raises(ValueError, match="CGPA must be between 0.0 and 10.0"):
        query_students_by_cgpa_threshold(conn=db_conn, threshold=-1.0)

    with pytest.raises(ValueError, match="Disallowed operator"):
        query_students_by_cgpa_threshold(conn=db_conn, threshold=8.0, operator="; DROP TABLE students; --")


# --------------------------------------------------------------------------
# Template 2 Tests: students_by_attendance_threshold
# --------------------------------------------------------------------------
def test_students_by_attendance_threshold_known_data(db_conn: sqlite3.Connection):
    """Verifies identification of students with attendance < 75%."""
    result = query_students_by_attendance_threshold(conn=db_conn, threshold=75.0, operator="<")
    # Deficient attendance records: STU005 (65%, 70%), STU009 (62.5%), STU015 (67.5%)
    assert result.row_count >= 3
    low_att_students = {r["student_id"] for r in result.rows}
    assert "STU005" in low_att_students
    assert "STU009" in low_att_students
    assert "STU015" in low_att_students


def test_students_by_attendance_threshold_validation(db_conn: sqlite3.Connection):
    """Verifies invalid percentage numbers are rejected."""
    with pytest.raises(ValueError, match="Percentage must be between 0.0 and 100.0"):
        query_students_by_attendance_threshold(conn=db_conn, threshold=150.0)


# --------------------------------------------------------------------------
# Template 3 Tests: company_eligibility_check
# --------------------------------------------------------------------------
def test_company_eligibility_check_eligible(db_conn: sqlite3.Connection):
    """STU001 (CS, CGPA 9.4) meets TechNova Systems criteria (min 8.5, CS/IT)."""
    result = query_company_eligibility_check("STU001", "TechNova Systems", conn=db_conn)
    assert result.row_count == 1
    row = result.rows[0]
    assert row["cgpa_met"] is True
    assert row["department_met"] is True
    assert row["is_eligible"] is True
    assert row["reason"] == "Eligible for placement drive"


def test_company_eligibility_check_ineligible(db_conn: sqlite3.Connection):
    """STU005 (Electronics, CGPA 6.9) does NOT meet TechNova Systems criteria."""
    result = query_company_eligibility_check("STU005", "TechNova Systems", conn=db_conn)
    assert result.row_count == 1
    row = result.rows[0]
    assert row["cgpa_met"] is False
    assert row["department_met"] is False
    assert row["is_eligible"] is False
    assert "Ineligible" in row["reason"]


# --------------------------------------------------------------------------
# Template 4 Tests: students_eligible_for_company
# --------------------------------------------------------------------------
def test_students_eligible_for_company(db_conn: sqlite3.Connection):
    """Verifies all students eligible for TechNova Systems are returned."""
    result = query_students_eligible_for_company("TechNova Systems", conn=db_conn)
    assert result.row_count >= 2
    for row in result.rows:
        assert row["cgpa"] >= 8.5
        assert row["department"] in ["Computer Science", "Information Technology"]


def test_students_eligible_for_nonexistent_company(db_conn: sqlite3.Connection):
    """Verifies zero rows for unknown company."""
    result = query_students_eligible_for_company("Unknown Corp 999", conn=db_conn)
    assert result.row_count == 0


# --------------------------------------------------------------------------
# Template 5 Tests: student_skill_gap
# --------------------------------------------------------------------------
def test_student_skill_gap_analysis(db_conn: sqlite3.Connection):
    """STU001 has Python, SQL, Machine Learning. Check against skills requirement."""
    req_skills = ["Python", "SQL", "Docker", "Kubernetes"]
    result = query_student_skill_gap("STU001", req_skills, conn=db_conn)
    assert result.row_count == 1
    summary = result.rows[0]
    assert summary["matching_skills"] == ["Python", "SQL"]
    assert summary["missing_skills"] == ["Docker", "Kubernetes"]
    assert summary["has_all_skills"] is False
    assert summary["match_ratio"] == 0.5


# --------------------------------------------------------------------------
# Auxiliary Templates: schedule and student details
# --------------------------------------------------------------------------
def test_course_schedule_query(db_conn: sqlite3.Connection):
    """Verifies schedule lookup for CS301."""
    result = query_course_schedule("CS301", conn=db_conn)
    assert result.row_count == 2
    days = [r["day_of_week"] for r in result.rows]
    assert "Monday" in days
    assert "Wednesday" in days


def test_student_by_id_query(db_conn: sqlite3.Connection):
    """Verifies student lookup by ID."""
    result = query_student_by_id("STU001", conn=db_conn)
    assert result.row_count == 1
    assert result.rows[0]["name"] == "Aarav Sharma"
