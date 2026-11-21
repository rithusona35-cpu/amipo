"""Unit tests for whitelisted, parameterized SQL query templates."""

import sqlite3
import pytest

from app.database.init_db import get_db_connection
from app.database.query_templates import (
    _validate_cgpa,
    _validate_operator,
    _validate_percentage,
    _validate_student_id,
    query_all_class_schedules,
    query_company_eligibility_check,
    query_course_schedule,
    query_student_by_id,
    query_student_grades,
    query_student_skill_gap,
    query_students_by_attendance_threshold,
    query_students_by_cgpa_threshold,
    query_students_eligible_for_company,
    query_working_days_summary,
)


@pytest.fixture(scope="module")
def db_conn():
    """Provides a connection to the populated institutional database."""
    conn = get_db_connection("data/database/institution.db")
    yield conn
    conn.close()


# --------------------------------------------------------------------------
# Template 1 Tests: students_by_cgpa_threshold (Question Type 1)
# --------------------------------------------------------------------------
def test_students_by_cgpa_threshold_known_data(db_conn: sqlite3.Connection):
    """Verifies retrieval of students with CGPA >= 9.0."""
    result = query_students_by_cgpa_threshold(conn=db_conn, threshold=9.0, operator=">=")
    assert result.row_count == 4
    retrieved_ids = {r["student_id"] for r in result.rows}
    assert retrieved_ids == {"STU001", "STU004", "STU012", "STU016"}


def test_students_by_cgpa_threshold_operator_variations(db_conn: sqlite3.Connection):
    """Verifies retrieval with different whitelisted comparison operators."""
    # CGPA > 8.0: 9 students
    res_gt = query_students_by_cgpa_threshold(conn=db_conn, threshold=8.0, operator=">")
    assert res_gt.row_count == 9

    # CGPA < 7.0: 3 students (STU005, STU009, STU015)
    res_lt = query_students_by_cgpa_threshold(conn=db_conn, threshold=7.0, operator="<")
    assert res_lt.row_count == 3
    retrieved_ids = {r["student_id"] for r in res_lt.rows}
    assert retrieved_ids == {"STU005", "STU009", "STU015"}


def test_students_by_cgpa_threshold_with_department(db_conn: sqlite3.Connection):
    """Verifies department filtering alongside CGPA threshold."""
    result = query_students_by_cgpa_threshold(
        conn=db_conn, threshold=9.0, operator=">=", department="Information Technology"
    )
    assert result.row_count == 1
    assert result.rows[0]["student_id"] == "STU012"
    assert result.rows[0]["name"] == "Tanvi Deshmukh"


def test_students_by_cgpa_threshold_empty_results(db_conn: sqlite3.Connection):
    """Verifies graceful handling when no students match high CGPA threshold."""
    result = query_students_by_cgpa_threshold(conn=db_conn, threshold=9.99, operator=">=")
    assert result.row_count == 0
    assert result.rows == []
    snippets = result.to_citation_snippets()
    assert len(snippets) == 1
    assert snippets[0]["record_id"] == "db:v_students"
    assert "0 of" in snippets[0]["snippet"]


def test_students_by_cgpa_threshold_citations(db_conn: sqlite3.Connection):
    """Verifies citation snippets contain canonical primary key record IDs."""
    result = query_students_by_cgpa_threshold(conn=db_conn, threshold=9.0, operator=">=")
    snippets = result.to_citation_snippets()
    assert len(snippets) == 4
    for snip in snippets:
        assert snip["record_id"].startswith("students:STU")
        assert "name=" in snip["snippet"]
        assert "cgpa=" in snip["snippet"]


def test_students_by_cgpa_threshold_validation_errors(db_conn: sqlite3.Connection):
    """Verifies out-of-range CGPAs and invalid operators are rejected before SQL execution."""
    with pytest.raises(ValueError, match="CGPA must be between 0.0 and 10.0"):
        query_students_by_cgpa_threshold(conn=db_conn, threshold=12.5)

    with pytest.raises(ValueError, match="CGPA must be between 0.0 and 10.0"):
        query_students_by_cgpa_threshold(conn=db_conn, threshold=-1.0)

    with pytest.raises(ValueError, match="Disallowed operator"):
        query_students_by_cgpa_threshold(conn=db_conn, threshold=8.0, operator="; DROP TABLE students; --")


# --------------------------------------------------------------------------
# Template 2 Tests: students_by_attendance_threshold (Question Type 2)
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
    for r in result.rows:
        assert "detention_risk" in r


def test_students_by_attendance_threshold_deduplicated(db_conn: sqlite3.Connection):
    """Verifies student-level deduplication with minimum and average attendance aggregation."""
    result = query_students_by_attendance_threshold(
        conn=db_conn, threshold=75.0, operator="<", deduplicate_students=True
    )
    assert result.row_count == 3
    student_ids = [r["student_id"] for r in result.rows]
    assert len(student_ids) == len(set(student_ids))  # Exactly unique students
    assert set(student_ids) == {"STU005", "STU009", "STU015"}

    for r in result.rows:
        assert "min_attendance_percentage" in r
        assert "avg_attendance_percentage" in r
        assert "courses_below_threshold" in r
        assert r["min_attendance_percentage"] < 75.0


def test_students_by_attendance_threshold_with_course_filter(db_conn: sqlite3.Connection):
    """Verifies course_code filtering for attendance thresholds."""
    result = query_students_by_attendance_threshold(
        conn=db_conn, threshold=75.0, operator="<", course_code="CS301"
    )
    # Check that any returned records belong strictly to CS301
    for r in result.rows:
        assert r["course_code"] == "CS301"


def test_students_by_attendance_threshold_empty_results(db_conn: sqlite3.Connection):
    """Verifies empty results handling with custom citations when no students match."""
    result = query_students_by_attendance_threshold(conn=db_conn, threshold=10.0, operator="<")
    assert result.row_count == 0
    assert result.rows == []
    snippets = result.to_citation_snippets()
    assert len(snippets) == 1
    assert snippets[0]["record_id"] == "db:v_attendance"
    assert "0 of" in snippets[0]["snippet"]


def test_students_by_attendance_threshold_citations(db_conn: sqlite3.Connection):
    """Verifies citation snippets for attendance queries."""
    result = query_students_by_attendance_threshold(conn=db_conn, threshold=75.0, operator="<")
    snippets = result.to_citation_snippets()
    assert len(snippets) >= 3
    for snip in snippets:
        assert snip["record_id"].startswith("attendance:STU")
        assert "attendance_percentage=" in snip["snippet"]


def test_students_by_attendance_threshold_validation(db_conn: sqlite3.Connection):
    """Verifies invalid percentage numbers and operators are rejected."""
    with pytest.raises(ValueError, match="Percentage must be between 0.0 and 100.0"):
        query_students_by_attendance_threshold(conn=db_conn, threshold=150.0)

    with pytest.raises(ValueError, match="Percentage must be between 0.0 and 100.0"):
        query_students_by_attendance_threshold(conn=db_conn, threshold=-5.0)

    with pytest.raises(ValueError, match="Disallowed operator"):
        query_students_by_attendance_threshold(conn=db_conn, threshold=75.0, operator="LIKE")


# --------------------------------------------------------------------------
# Template 3 Tests: company_eligibility_check (Question Type 3)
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


def test_company_eligibility_check_nonexistent_student(db_conn: sqlite3.Connection):
    """Verifies graceful handling when student does not exist."""
    result = query_company_eligibility_check("STU999", "TechNova Systems", conn=db_conn)
    assert result.row_count == 0
    assert result.rows[0]["status"] == "Student not found"


def test_company_eligibility_check_nonexistent_company(db_conn: sqlite3.Connection):
    """Verifies graceful handling when company does not exist."""
    result = query_company_eligibility_check("STU001", "Fictional AI Corp 999", conn=db_conn)
    assert result.row_count == 0
    assert "No company found" in result.rows[0]["message"]


# --------------------------------------------------------------------------
# Template 4 Tests: students_eligible_for_company (Question Type 4)
# --------------------------------------------------------------------------
def test_students_eligible_for_company(db_conn: sqlite3.Connection):
    """Verifies all students eligible for TechNova Systems are returned."""
    result = query_students_eligible_for_company("TechNova Systems", conn=db_conn)
    assert result.row_count >= 2
    eligible_ids = {r["student_id"] for r in result.rows}
    assert "STU001" in eligible_ids
    assert "STU016" in eligible_ids
    for row in result.rows:
        assert row["cgpa"] >= 8.5
        assert row["department"] in ["Computer Science", "Information Technology"]


def test_students_eligible_for_nonexistent_company(db_conn: sqlite3.Connection):
    """Verifies zero rows for unknown company."""
    result = query_students_eligible_for_company("Unknown Corp 999", conn=db_conn)
    assert result.row_count == 0
    assert "No company found" in result.rows[0]["message"]


def test_students_eligible_for_company_citations(db_conn: sqlite3.Connection):
    """Verifies citation generation for company eligibility results."""
    result = query_students_eligible_for_company("TechNova Systems", conn=db_conn)
    snippets = result.to_citation_snippets()
    assert len(snippets) >= 2
    for snip in snippets:
        assert snip["record_id"].startswith("companies:STU")
        assert "cgpa=" in snip["snippet"]


# --------------------------------------------------------------------------
# Template 5 Tests: student_skill_gap (Question Type 5)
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


def test_student_skill_gap_nonexistent_student(db_conn: sqlite3.Connection):
    """Verifies graceful handling of nonexistent student in skill gap query."""
    result = query_student_skill_gap("STU999", ["Python", "Java"], conn=db_conn)
    assert result.row_count == 0
    assert result.rows[0]["status"] == "Student not found"


def test_student_skill_gap_empty_skills_raises(db_conn: sqlite3.Connection):
    """Verifies error raised when required_skills list is empty."""
    with pytest.raises(ValueError, match="required_skills list must not be empty"):
        query_student_skill_gap("STU001", [], conn=db_conn)


# --------------------------------------------------------------------------
# Template 6 Tests: student_grades (Question Type 6)
# --------------------------------------------------------------------------
def test_student_grades_known_student(db_conn: sqlite3.Connection):
    """Verifies retrieval of academic performance and arrears calculations."""
    result = query_student_grades("STU001", conn=db_conn)
    assert result.row_count >= 2
    courses = {r["course_code"] for r in result.rows}
    assert "CS301" in courses
    assert "CS302" in courses
    for r in result.rows:
        assert r["student_id"] == "STU001"
        assert "grade" in r
        assert "standing_arrears" in r
        assert "historical_arrears" in r
        assert r["standing_arrears"] == 0


def test_student_grades_course_filter(db_conn: sqlite3.Connection):
    """Verifies grade lookup filtered by specific course code."""
    result = query_student_grades("STU001", course_code="CS301", conn=db_conn)
    assert result.row_count == 1
    assert result.rows[0]["course_code"] == "CS301"
    assert result.rows[0]["grade"] == "A+"


def test_student_grades_nonexistent_student(db_conn: sqlite3.Connection):
    """Verifies zero rows returned for unknown student ID in grades query."""
    result = query_student_grades("STU999", conn=db_conn)
    assert result.row_count == 0
    assert result.rows == []


def test_student_grades_citations(db_conn: sqlite3.Connection):
    """Verifies citation snippets contain grades:{student_id}:{course_code}."""
    result = query_student_grades("STU001", conn=db_conn)
    snippets = result.to_citation_snippets()
    assert len(snippets) >= 2
    for snip in snippets:
        assert snip["record_id"].startswith("grades:STU001:")
        assert "grade=" in snip["snippet"]


# --------------------------------------------------------------------------
# Template 7 Tests: Schedules & Working Days (Question Type 7)
# --------------------------------------------------------------------------
def test_working_days_summary(db_conn: sqlite3.Connection):
    """Verifies operational working days summary with class counts and time spans."""
    result = query_working_days_summary(conn=db_conn)
    assert result.row_count == 6  # Monday through Saturday
    days = [r["day_of_week"] for r in result.rows]
    assert days == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    for r in result.rows:
        assert r["scheduled_classes"] == 4
        assert r["earliest_slot"] in ("09:00 - 10:30", "09:00 - 11:00")
        assert r["latest_slot"] in ("14:00 - 15:30", "11:00 - 13:00")


def test_all_class_schedules(db_conn: sqlite3.Connection):
    """Verifies retrieval of all scheduled course lectures."""
    result = query_all_class_schedules(conn=db_conn)
    assert result.row_count == 24  # 6 days * 4 slots


def test_all_class_schedules_day_filter(db_conn: sqlite3.Connection):
    """Verifies filtering schedule by day of week."""
    result = query_all_class_schedules(day_of_week="Monday", conn=db_conn)
    assert result.row_count == 4
    for r in result.rows:
        assert r["day_of_week"] == "Monday"


def test_course_schedule_query(db_conn: sqlite3.Connection):
    """Verifies schedule lookup for CS301."""
    result = query_course_schedule("CS301", conn=db_conn)
    assert result.row_count == 2
    days = [r["day_of_week"] for r in result.rows]
    assert "Monday" in days
    assert "Wednesday" in days


def test_course_schedule_nonexistent_course(db_conn: sqlite3.Connection):
    """Verifies zero rows for unknown course code."""
    result = query_course_schedule("XYZ999", conn=db_conn)
    assert result.row_count == 0


def test_course_schedule_citations(db_conn: sqlite3.Connection):
    """Verifies citation snippets format for schedules."""
    result = query_course_schedule("CS301", conn=db_conn)
    snippets = result.to_citation_snippets()
    assert len(snippets) == 2
    for snip in snippets:
        assert snip["record_id"].startswith("schedules:CS301:")


# --------------------------------------------------------------------------
# General / Auxiliary Template Tests
# --------------------------------------------------------------------------
def test_student_by_id_query(db_conn: sqlite3.Connection):
    """Verifies student lookup by ID."""
    result = query_student_by_id("STU001", conn=db_conn)
    assert result.row_count == 1
    assert result.rows[0]["name"] == "Aarav Sharma"
    assert result.rows[0]["cgpa"] == 9.4


def test_student_by_id_nonexistent(db_conn: sqlite3.Connection):
    """Verifies zero rows returned for unknown student ID."""
    result = query_student_by_id("STU999", conn=db_conn)
    assert result.row_count == 0


# --------------------------------------------------------------------------
# Security & Parameter Validation Tests
# --------------------------------------------------------------------------
def test_security_input_validation():
    """Verifies strict parameter validators prevent invalid inputs or injections."""
    # CGPA validator
    assert _validate_cgpa(8.5) == 8.5
    assert _validate_cgpa("9.2") == 9.2
    with pytest.raises(ValueError):
        _validate_cgpa(-0.1)
    with pytest.raises(ValueError):
        _validate_cgpa(10.1)
    with pytest.raises(ValueError):
        _validate_cgpa("not-a-number")

    # Percentage validator
    assert _validate_percentage(75.0) == 75.0
    assert _validate_percentage("60.5") == 60.5
    with pytest.raises(ValueError):
        _validate_percentage(-1.0)
    with pytest.raises(ValueError):
        _validate_percentage(100.1)
    with pytest.raises(ValueError):
        _validate_percentage("bad")

    # Operator validator
    assert _validate_operator(">=") == ">="
    assert _validate_operator("<") == "<"
    assert _validate_operator(" = ") == "="
    with pytest.raises(ValueError, match="Disallowed operator"):
        _validate_operator("!=")
    with pytest.raises(ValueError, match="Disallowed operator"):
        _validate_operator("LIKE")
    with pytest.raises(ValueError, match="Disallowed operator"):
        _validate_operator("UNION SELECT")

    # Student ID validator
    assert _validate_student_id("stu001") == "STU001"
    with pytest.raises(ValueError):
        _validate_student_id("")
    with pytest.raises(ValueError):
        _validate_student_id("STU000000000000000000000001")  # > 20 chars
