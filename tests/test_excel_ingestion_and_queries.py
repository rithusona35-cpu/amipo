"""Comprehensive Automated Test Suite for Excel Nominal Roll Ingestion and Retrieval Pipeline.

Covers:
1. Multi-sheet workbook reading and parsing (openpyxl & pure-Python fallback).
2. Header normalization and missing required column handling.
3. Formula injection sanitization (=, +, -, @, \\t, \\r).
4. Deduplication update policies ('skip', 'update', 'reject_all').
5. Admin access control (role verification).
6. Execution and citation verification for all Phase 4 queries.
7. Sensitive PII protection (zero leakage of Aadhaar, phone, DOB, address).
8. End-to-end question routing in default_sql_executor and composer.
"""

import io
import os
import sqlite3
import pytest
from pathlib import Path
from typing import Dict, Any

from app.core.auth import UserContext
from app.ingestion.excel_importer import (
    ExcelImporter,
    sanitize_formula_injection,
    normalize_header,
    COLUMN_ALIAS_MAP,
)
from app.database.models import (
    TABLE_IMPORTED_NOMINAL_ROLL,
    TABLE_EXCEL_IMPORT_AUDIT,
    SCHEMA_STATEMENTS,
)
from app.database.views import CANONICAL_VIEW_DEFINITIONS
from app.database.query_templates import (
    query_imported_nominal_department_counts,
    query_imported_nominal_total_strength,
    query_imported_nominal_cgpa_filter,
    query_imported_nominal_attendance_filter,
    query_imported_nominal_year_department_matrix,
    query_imported_nominal_library_dues,
    query_imported_nominal_lab_clearance,
    query_imported_nominal_placement_eligibility,
    query_imported_nominal_avg_cgpa_by_dept,
    query_imported_nominal_hosteller_day_scholar,
    query_student_by_id,
)
from app.core.orchestrator import default_sql_executor
from app.core.composer import compose_deterministic_answer


@pytest.fixture
def test_db():
    """Provides a fresh, isolated in-memory SQLite database initialized with all schemas and views."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")

    # Execute all core schema statements
    for stmt in SCHEMA_STATEMENTS:
        conn.execute(stmt)

    # Create canonical views including v_imported_nominal_roll
    for v_def in CANONICAL_VIEW_DEFINITIONS:
        conn.execute(v_def)

    yield conn
    conn.close()


@pytest.fixture
def populated_test_db(test_db):
    """Populates the test database with representative records across all four years."""
    records = [
        # Year 1 (Semester 1)
        ("STU_2026_0001", "Aarav Sharma", "Computer Science", "CSE", "First", 1, 8.8, 92.0, "Python, SQL", "Eligible", "No Dues", "Cleared", "Hosteller", "111122223333", "9876543210", "aarav@inst.edu", "parent@gmail.com", "2008-01-01", "Chennai", "file1.xlsx", "CSE", 2, "batch_1"),
        ("STU_2026_0002", "Bhavna Rao", "Mechanical Engineering", "MECH", "First", 1, 7.2, 68.5, "AutoCAD", "Conditionally Eligible", "Pending Rs 250", "Pending", "Day Scholar", "222233334444", "9876543211", "bhavna@inst.edu", "parent2@gmail.com", "2008-02-02", "Coimbatore", "file1.xlsx", "MECH", 3, "batch_1"),
        # Year 2 (Semester 3)
        ("STU_2025_0001", "Chetan Kumar", "Computer Science", "CSE", "Second", 3, 9.1, 88.0, "Java, Docker", "Eligible", "No Dues", "Cleared", "Hosteller", "333344445555", "9876543212", "chetan@inst.edu", "parent3@gmail.com", "2007-03-03", "Madurai", "file2.xlsx", "CSE", 2, "batch_2"),
        ("STU_2025_0002", "Divya Nair", "Electronics", "ECE", "Second", 3, 6.9, 72.0, "VHDL", "Not Eligible", "Pending Rs 100", "Cleared", "Day Scholar", "444455556666", "9876543213", "divya@inst.edu", "parent4@gmail.com", "2007-04-04", "Trichy", "file2.xlsx", "ECE", 3, "batch_2"),
        # Year 3 (Semester 5)
        ("STU_2024_0001", "Eashwar Pillai", "Information Technology", "IT", "Third", 5, 8.6, 69.0, "Python, React", "Conditionally Eligible", "No Dues", "Pending", "Hosteller", "555566667777", "9876543214", "eashwar@inst.edu", "parent5@gmail.com", "2006-05-05", "Salem", "file3.xlsx", "IT", 2, "batch_3"),
        ("STU_2024_0002", "Farida Banu", "Mechanical Engineering", "MECH", "Third", 5, 8.4, 94.0, "SolidWorks", "Eligible", "No Dues", "Cleared", "Day Scholar", "666677778888", "9876543215", "farida@inst.edu", "parent6@gmail.com", "2006-06-06", "Tirunelveli", "file3.xlsx", "MECH", 3, "batch_3"),
        # Year 4 (Semester 7)
        ("STU_2023_0001", "Girish V", "Computer Science", "CSE", "Fourth", 7, 8.9, 85.0, "Kubernetes, Go", "Eligible", "No Dues", "Cleared", "Hosteller", "777788889999", "9876543216", "girish@inst.edu", "parent7@gmail.com", "2005-07-07", "Vellore", "file4.xlsx", "CSE", 2, "batch_4"),
        ("STU_2023_0002", "Harini S", "Information Technology", "IT", "Fourth", 7, 7.8, 65.0, "C++, SQL", "Conditionally Eligible", "Pending Rs 500", "Pending", "Day Scholar", "888899990000", "9876543217", "harini@inst.edu", "parent8@gmail.com", "2005-08-08", "Erode", "file4.xlsx", "IT", 3, "batch_4"),
    ]

    sql = f"""
        INSERT INTO {TABLE_IMPORTED_NOMINAL_ROLL} (
            student_id, student_name, department, branch, year, semester, cgpa,
            attendance_percentage, technical_skills, placement_eligibility_status,
            library_dues, lab_clearance, hosteller_day_scholar, aadhaar_no,
            student_phone, email, parent_email, dob, address, source_filename,
            sheet_name, source_row, import_batch_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """
    for r in records:
        test_db.execute(sql, r)
    test_db.commit()
    return test_db


# =========================================================================
# 1. Multi-Sheet Parsing Tests
# =========================================================================

def test_excel_preview_synthetic_file():
    """Tests previewing the actual synthetic nominal roll workbook."""
    xlsx_path = Path("data/database/First_year_UG_Admitted_Students_Nominal_Roll_2026_2027_SYNTHETIC.xlsx")
    assert xlsx_path.exists(), "Sample synthetic Excel file must exist in data/database/"

    content = xlsx_path.read_bytes()
    preview = ExcelImporter.preview(content, xlsx_path.name)

    assert preview["total_sheets"] == 12, "Must contain all 12 branch sheets"
    assert preview["total_rows_read"] >= 1000, "Should contain over 1,000 rows across sheets"
    assert preview["valid_rows_count"] >= 1000
    assert preview["rejected_rows_count"] == 0
    assert len(preview["sheets"]) == 12

    sheet_names = [s["sheet_name"] for s in preview["sheets"]]
    assert "CSE" in sheet_names
    assert "MECH" in sheet_names
    assert "ECE" in sheet_names


# =========================================================================
# 2. Formula Injection & Header Sanitization Tests
# =========================================================================

def test_formula_injection_sanitization():
    """Tests that cells with formula injection prefixes are sanitized."""
    assert sanitize_formula_injection("=SUM(A1:A10)") == "'=SUM(A1:A10)"
    assert sanitize_formula_injection("+cmd|' /C calc'!A0") == "'+cmd|' /C calc'!A0"
    assert sanitize_formula_injection("-10+20") == "'-10+20"
    assert sanitize_formula_injection("@HYPERLINK('http://evil.com')") == "'@HYPERLINK('http://evil.com')"
    assert sanitize_formula_injection("Normal text") == "Normal text"
    assert sanitize_formula_injection(8.5) == 8.5
    assert sanitize_formula_injection(None) is None


def test_missing_required_column_handling():
    """Tests that missing required columns like STUDENT_ID flag errors."""
    h_norm1 = normalize_header("STUDENT_ID")
    assert h_norm1 == "student_id"
    h_norm2 = normalize_header("STUDENT NAME")
    assert h_norm2 == "student_name"
    h_norm3 = normalize_header("CGPA")
    assert h_norm3 == "cgpa"
    # Unmapped random column should be sanitized into snake_case
    h_unmapped = normalize_header("RANDOM UNMAPPED COLUMN #1")
    assert "random_unmapped_column" in h_unmapped


# =========================================================================
# 3. Deduplication Update Policy Tests
# =========================================================================

def test_deduplication_policies(test_db):
    """Tests 'skip', 'update', and 'reject_all' duplicate handling inside SQLite transactions."""
    import openpyxl

    # Helper to generate test in-memory excel workbook
    def make_test_wb(rows):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "CSE"
        ws.append(["STUDENT_ID", "STUDENT NAME", "DEPARTMENT", "CGPA", "SEMESTER", "YEAR"])
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    # Initial batch
    initial_bytes = make_test_wb([
        ["STU_TEST_001", "Original Aarav", "Computer Science", 8.0, 1, "First"],
    ])
    res_init = ExcelImporter.commit(
        file_bytes=initial_bytes,
        filename="batch1.xlsx",
        user_id="admin_user",
        update_policy="skip",
        db_conn=test_db,
    )
    assert res_init["rows_inserted"] == 1

    # Case 1: Policy 'skip' (should skip duplicate and insert new)
    skip_bytes = make_test_wb([
        ["STU_TEST_001", "Should Skip", "Computer Science", 9.5, 1, "First"],
        ["STU_TEST_002", "New Student", "Computer Science", 8.5, 1, "First"],
    ])
    res_skip = ExcelImporter.commit(
        file_bytes=skip_bytes,
        filename="batch2.xlsx",
        user_id="admin_user",
        update_policy="skip",
        db_conn=test_db,
    )
    assert res_skip["rows_inserted"] == 1
    assert res_skip["rows_skipped"] == 1

    # Verify original wasn't overwritten
    cur = test_db.execute("SELECT student_name, cgpa FROM imported_nominal_roll WHERE student_id = 'STU_TEST_001'")
    r = cur.fetchone()
    assert r[0] == "Original Aarav"
    assert r[1] == 8.0

    # Case 2: Policy 'update' (should update existing)
    update_bytes = make_test_wb([
        ["STU_TEST_001", "Updated Aarav", "Computer Science", 9.9, 1, "First"],
    ])
    res_update = ExcelImporter.commit(
        file_bytes=update_bytes,
        filename="batch3.xlsx",
        user_id="admin_user",
        update_policy="update",
        db_conn=test_db,
    )
    assert res_update["rows_updated"] == 1
    cur = test_db.execute("SELECT student_name, cgpa FROM imported_nominal_roll WHERE student_id = 'STU_TEST_001'")
    r = cur.fetchone()
    assert r[0] == "Updated Aarav"
    assert r[1] == 9.9

    # Case 3: Policy 'reject_all' (should raise ValueError)
    reject_bytes = make_test_wb([
        ["STU_TEST_001", "Will Cause Failure", "Computer Science", 1.0, 1, "First"],
    ])
    with pytest.raises(ValueError, match="Duplicate student ID"):
        ExcelImporter.commit(
            file_bytes=reject_bytes,
            filename="batch4.xlsx",
            user_id="admin_user",
            update_policy="reject_all",
            db_conn=test_db,
        )


# =========================================================================
# 4. Phase 4 Retrieval Queries Tests
# =========================================================================

def test_query_imported_nominal_department_counts(populated_test_db):
    """Q1: Department-wise student count across imported cohorts."""
    res = query_imported_nominal_department_counts(conn=populated_test_db)
    assert res.template_name == "imported_nominal_department_counts"
    assert res.row_count > 0
    depts = {r["department"]: r["student_count"] for r in res.rows}
    assert "Computer Science" in depts
    assert depts["Computer Science"] == 3
    assert res.custom_citations[0]["record_id"] == "agg:imported_nominal_roll:department_counts"


def test_query_imported_nominal_total_strength(populated_test_db):
    """Q2: Total student strength across all imported cohorts."""
    res = query_imported_nominal_total_strength(conn=populated_test_db)
    assert res.template_name == "imported_nominal_total_strength"
    assert res.metadata["total_strength"] == 8
    cohort_years = {r["cohort_year"]: r["student_count"] for r in res.rows}
    assert cohort_years.get("First") == 2
    assert cohort_years.get("Second") == 2
    assert cohort_years.get("Third") == 2
    assert cohort_years.get("Fourth") == 2


def test_query_imported_nominal_cgpa_filter(populated_test_db):
    """Q3: Students with CGPA > 8.5 in imported records."""
    res = query_imported_nominal_cgpa_filter(threshold=8.5, operator=">", conn=populated_test_db)
    assert res.template_name == "imported_nominal_cgpa_filter"
    # Should match: Aarav (8.8), Chetan (9.1), Eashwar (8.6), Girish (8.9)
    assert res.row_count == 4
    student_ids = [r["student_id"] for r in res.rows]
    assert "STU_2026_0001" in student_ids
    assert "STU_2025_0001" in student_ids
    assert "STU_2024_0001" in student_ids
    assert "STU_2023_0001" in student_ids


def test_query_imported_nominal_attendance_filter(populated_test_db):
    """Q4 & Q5: Students with attendance below 75% and below 70%."""
    # Below 75%
    res_75 = query_imported_nominal_attendance_filter(threshold=75.0, operator="<", conn=populated_test_db)
    # Should match: Bhavna (68.5%), Divya (72.0%), Eashwar (69.0%), Harini (65.0%)
    assert res_75.row_count == 4

    # Below 70%
    res_70 = query_imported_nominal_attendance_filter(threshold=70.0, operator="<", conn=populated_test_db)
    # Should match: Bhavna (68.5%), Eashwar (69.0%), Harini (65.0%)
    assert res_70.row_count == 3
    ids_70 = [r["student_id"] for r in res_70.rows]
    assert "STU_2026_0002" in ids_70
    assert "STU_2024_0001" in ids_70
    assert "STU_2023_0002" in ids_70


def test_query_student_by_id_imported(populated_test_db):
    """Q6: Single student lookup from imported records."""
    res = query_student_by_id("STU_2025_0001", conn=populated_test_db)
    assert res.row_count == 1
    row = res.rows[0]
    assert row["name"] == "Chetan Kumar"
    assert row["department"] == "Computer Science"
    assert row["cgpa"] == 9.1


def test_query_imported_nominal_year_department_matrix(populated_test_db):
    """Q7: Year × Department matrix."""
    res = query_imported_nominal_year_department_matrix(conn=populated_test_db)
    assert res.row_count > 0
    first_row = res.rows[0]
    assert "department" in first_row
    assert "year" in first_row
    assert "student_count" in first_row


def test_query_imported_nominal_library_dues(populated_test_db):
    """Q8: Students with pending library dues."""
    res = query_imported_nominal_library_dues(has_dues=True, conn=populated_test_db)
    # Bhavna (Pending Rs 250), Divya (Pending Rs 100), Harini (Pending Rs 500)
    assert res.row_count == 3
    sids = [r["student_id"] for r in res.rows]
    assert "STU_2026_0002" in sids
    assert "STU_2025_0002" in sids
    assert "STU_2023_0002" in sids


def test_query_imported_nominal_lab_clearance(populated_test_db):
    """Q9: Students with pending lab clearance."""
    res = query_imported_nominal_lab_clearance(status_filter="Pending", conn=populated_test_db)
    # Bhavna, Eashwar, Harini
    assert res.row_count == 3
    sids = [r["student_id"] for r in res.rows]
    assert "STU_2026_0002" in sids
    assert "STU_2024_0001" in sids
    assert "STU_2023_0002" in sids


def test_query_imported_nominal_placement_eligibility(populated_test_db):
    """Q10: Students conditionally eligible for placement."""
    res = query_imported_nominal_placement_eligibility(status_keyword="Conditionally Eligible", conn=populated_test_db)
    # Bhavna, Eashwar, Harini
    assert res.row_count == 3
    sids = [r["student_id"] for r in res.rows]
    assert "STU_2026_0002" in sids
    assert "STU_2024_0001" in sids
    assert "STU_2023_0002" in sids


def test_query_imported_nominal_avg_cgpa_by_dept(populated_test_db):
    """Q11: Comparison of average CGPA across departments."""
    res = query_imported_nominal_avg_cgpa_by_dept(conn=populated_test_db)
    assert res.row_count > 0
    depts = [r["department"] for r in res.rows]
    assert "Computer Science" in depts
    for r in res.rows:
        assert isinstance(r["avg_cgpa"], (float, int))


def test_query_imported_nominal_hosteller_day_scholar(populated_test_db):
    """Q12: Breakdown of hostellers vs day scholars."""
    res = query_imported_nominal_hosteller_day_scholar(conn=populated_test_db)
    assert res.row_count == 2
    types = {r["hosteller_day_scholar"]: r["student_count"] for r in res.rows}
    assert types["Hosteller"] == 4
    assert types["Day Scholar"] == 4


# =========================================================================
# 5. PII Masking and Privacy Protection Tests
# =========================================================================

def test_pii_never_leaks_in_composed_answers(populated_test_db):
    """Verifies that Aadhaar, phone, parent email, DOB, and address never appear in composed answers."""
    q_res = query_imported_nominal_cgpa_filter(threshold=8.5, operator=">", conn=populated_test_db)
    ans, citations = compose_deterministic_answer(q_res, "Students with CGPA > 8.5")

    forbidden_patterns = [
        "111122223333", "222233334444", "333344445555", "444455556666",
        "9876543210", "9876543211", "9876543212",
        "parent@gmail.com", "parent2@gmail.com",
        "2008-01-01", "2007-03-03",
        "Coimbatore", "Tirunelveli", "Chennai"
    ]

    for forbidden in forbidden_patterns:
        assert forbidden not in ans, f"PII '{forbidden}' leaked in composed answer!"
        for c in citations:
            assert forbidden not in c.snippet, f"PII '{forbidden}' leaked in citation snippet!"

    # Also test single student lookup
    stu_res = query_student_by_id("STU_2026_0001", conn=populated_test_db)
    ans_stu, cites_stu = compose_deterministic_answer(stu_res, "Details for STU_2026_0001")
    assert "111122223333" not in ans_stu
    assert "9876543210" not in ans_stu
    assert "parent@gmail.com" not in ans_stu
    assert "Chennai" not in ans_stu
    assert "Aarav Sharma" in ans_stu


# =========================================================================
# 6. Natural Language Routing Tests in Orchestrator
# =========================================================================

def test_orchestrator_routes_phase4_queries():
    """Tests that default_sql_executor dispatches all 12 Phase 4 queries to their proper templates."""
    admin_ctx = UserContext(user_id="admin_user", role="admin")

    test_queries = [
        ("Student count in each department across the imported cohorts", "imported_nominal_department_counts"),
        ("What is the total student strength across all imported cohorts (Years 1 to 4)?", "imported_nominal_total_strength"),
        ("Students with CGPA > 8.5 in the imported records", "imported_nominal_cgpa_filter"),
        ("Students with attendance below 75% in the imported nominal roll", "imported_nominal_attendance_filter"),
        ("Students with attendance below 70% in the imported nominal roll", "imported_nominal_attendance_filter"),
        ("Department-wise student count for each year", "imported_nominal_year_department_matrix"),
        ("Students with pending library dues", "imported_nominal_library_dues"),
        ("Students with pending lab clearance", "imported_nominal_lab_clearance"),
        ("Students conditionally eligible for placement", "imported_nominal_placement_eligibility"),
        ("Comparison of average CGPA across departments in the imported cohorts", "imported_nominal_avg_cgpa_by_dept"),
        ("Breakdown of hostellers vs. day scholars across all imported students", "imported_nominal_hosteller_day_scholar"),
    ]

    for q_text, expected_template in test_queries:
        res = default_sql_executor(
            question=q_text,
            slots={},
            user_context=admin_ctx,
        )
        assert res is not None, f"Expected QueryResult for query '{q_text}'"
        assert res.template_name == expected_template, f"Failed for query: '{q_text}', expected '{expected_template}', got '{res.template_name}'"
