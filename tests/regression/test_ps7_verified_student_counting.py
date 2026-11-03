"""Unit and Regression Test Suite for PS7 Verified Student Population Counting.

Covers all 7 verification criteria mandated by PS7:
1. Overlapping records detection and deduplication.
2. Disjoint records verification.
3. Duplicate student identifiers handling.
4. Missing identifiers handling (NULL / whitespace).
5. Inactive, graduated, and withdrawn students filtering.
6. Different academic years and cohorts separation.
7. Incomplete dataset detection and safe non-total reporting.
"""

import sqlite3
import pytest

from app.database.student_counting import (
    verify_and_count_student_populations,
    PopulationVerificationResult,
)
from app.database.query_templates import count_total, UserContext
from app.core.composer import compose_deterministic_answer


@pytest.fixture
def memory_db():
    """Provides a fresh in-memory SQLite connection."""
    conn = sqlite3.connect(":memory:")
    yield conn
    conn.close()


# =============================================================================
# 1. Real Institutional Database Audit Test
# =============================================================================
def test_real_database_population_audit():
    """Verifies that the live institution.db is correctly analyzed:
    - 16 senior students in v_students.
    - 1096 first-year nominal roll admissions in v_admitted_students.
    - 0 overlap (disjoint).
    - Incomplete cohorts detected (missing semesters 2, 3, 5, 7, 8).
    - Authoritative total is None (no unverified sum returned).
    """
    real_conn = sqlite3.connect("data/database/institution.db")
    try:
        audit = verify_and_count_student_populations(real_conn)
        assert audit.senior_count == 16
        assert audit.admitted_count == 1096
        assert audit.overlap_count == 0
        assert audit.is_disjoint is True
        assert audit.completeness_established is False
        assert audit.authoritative_total is None
        assert audit.status == "incomplete_cohorts"
        assert len(audit.completeness_reasons) >= 1
        assert any("Missing academic semesters" in r for r in audit.completeness_reasons)
    finally:
        real_conn.close()


# =============================================================================
# 2. Overlapping Records Test
# =============================================================================
def test_overlapping_records_detection_and_deduplication(memory_db):
    """Verifies that students present in both populations are detected and deduplicated."""
    memory_db.executescript("""
        CREATE TABLE students (
            student_id TEXT PRIMARY KEY,
            name TEXT,
            department TEXT,
            semester INTEGER,
            cgpa REAL,
            email TEXT
        );
        CREATE TABLE admitted_students (
            student_id TEXT PRIMARY KEY,
            student_name TEXT,
            department TEXT,
            semester INTEGER,
            email TEXT
        );
    """)

    # Populate 3 disjoint seniors, 2 overlapping students
    memory_db.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?, ?);", [
        ("STU001", "Aarav Sharma", "Computer Science", 6, 9.4, "aarav@inst.edu"),
        ("STU002", "Priya Patel", "Computer Science", 6, 8.7, "priya@inst.edu"),
        ("STU003", "Rohan Verma", "Information Technology", 6, 7.8, "rohan@inst.edu"),
        ("STU_SHARED_1", "Shared One", "Mechanical", 4, 8.0, "shared1@inst.edu"),
        ("STU_SHARED_2", "Shared Two", "Electronics", 4, 7.5, "shared2@inst.edu"),
    ])

    memory_db.executemany("INSERT INTO admitted_students VALUES (?, ?, ?, ?, ?);", [
        ("ADM001", "New Student 1", "Computer Science", 1, "new1@inst.edu"),
        ("ADM002", "New Student 2", "Information Technology", 1, "new2@inst.edu"),
        ("STU_SHARED_1", "Shared One", "Mechanical", 1, "shared1@inst.edu"),
        ("STU_SHARED_2", "Shared Two", "Electronics", 1, "shared2@inst.edu"),
    ])

    audit = verify_and_count_student_populations(memory_db)
    assert audit.senior_count == 5
    assert audit.admitted_count == 4
    assert audit.overlap_count == 2
    assert audit.is_disjoint is False
    assert set(audit.overlapping_ids) == {"STU_SHARED_1", "STU_SHARED_2"}


# =============================================================================
# 3. Disjoint and Complete Records Test
# =============================================================================
def test_disjoint_and_complete_dataset(memory_db):
    """Verifies that when all 8 semesters and all departments are represented
    with zero overlapping IDs, completeness is established and authoritative total is calculated.
    """
    memory_db.executescript("""
        CREATE TABLE students (
            student_id TEXT PRIMARY KEY,
            name TEXT,
            department TEXT,
            semester INTEGER
        );
        CREATE TABLE admitted_students (
            student_id TEXT PRIMARY KEY,
            student_name TEXT,
            department TEXT,
            semester INTEGER
        );
    """)

    # First-year in admitted_students (Semesters 1 and 2)
    memory_db.executemany("INSERT INTO admitted_students VALUES (?, ?, ?, ?);", [
        ("ADM001", "Student A", "CSE", 1),
        ("ADM002", "Student B", "ECE", 1),
        ("ADM003", "Student C", "CSE", 2),
        ("ADM004", "Student D", "ECE", 2),
    ])

    # Senior students in students (Semesters 3, 4, 5, 6, 7, 8 across both CSE and ECE)
    memory_db.executemany("INSERT INTO students VALUES (?, ?, ?, ?);", [
        ("STU001", "Senior 1", "CSE", 3),
        ("STU002", "Senior 2", "ECE", 4),
        ("STU003", "Senior 3", "CSE", 5),
        ("STU004", "Senior 4", "ECE", 6),
        ("STU005", "Senior 5", "CSE", 7),
        ("STU006", "Senior 6", "ECE", 8),
    ])

    audit = verify_and_count_student_populations(memory_db)
    assert audit.senior_count == 6
    assert audit.admitted_count == 4
    assert audit.overlap_count == 0
    assert audit.is_disjoint is True
    assert audit.completeness_established is True
    assert audit.authoritative_total == 10
    assert audit.status == "complete_disjoint"


# =============================================================================
# 4. Duplicate Student Identifiers Test
# =============================================================================
def test_duplicate_student_identifiers_handling(memory_db):
    """Verifies that duplicate student IDs within the same table are identified and deduplicated."""
    memory_db.executescript("""
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT,
            name TEXT,
            department TEXT,
            semester INTEGER
        );
    """)

    # Insert duplicates of STU001
    memory_db.executemany("INSERT INTO students (student_id, name, department, semester) VALUES (?, ?, ?, ?);", [
        ("STU001", "Aarav Sharma", "Computer Science", 6),
        ("STU001", "Aarav Sharma Duplicate", "Computer Science", 6),
        ("STU002", "Priya Patel", "Computer Science", 6),
    ])

    audit = verify_and_count_student_populations(memory_db)
    assert audit.senior_count == 2  # Deduplicated distinct count
    assert audit.duplicate_senior_ids == ["STU001"]


# =============================================================================
# 5. Missing Identifiers Test (NULL / Whitespace)
# =============================================================================
def test_missing_identifiers_exclusion(memory_db):
    """Verifies that records with NULL or blank student IDs are excluded from verified counts."""
    memory_db.executescript("""
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT,
            name TEXT,
            department TEXT,
            semester INTEGER
        );
    """)

    memory_db.executemany("INSERT INTO students (student_id, name, department, semester) VALUES (?, ?, ?, ?);", [
        ("STU001", "Valid Student 1", "Computer Science", 6),
        ("STU002", "Valid Student 2", "Computer Science", 6),
        (None, "Ghost Record 1", "Computer Science", 6),
        ("", "Ghost Record 2", "Computer Science", 6),
        ("   ", "Ghost Record 3", "Computer Science", 6),
    ])

    audit = verify_and_count_student_populations(memory_db)
    assert audit.senior_count == 2
    assert audit.missing_senior_ids_count == 3


# =============================================================================
# 6. Inactive / Graduated / Withdrawn Students Test
# =============================================================================
def test_inactive_and_graduated_students_filtering(memory_db):
    """Verifies that students with inactive, graduated, or withdrawn status are properly filtered."""
    memory_db.executescript("""
        CREATE TABLE students (
            student_id TEXT PRIMARY KEY,
            name TEXT,
            department TEXT,
            semester INTEGER,
            status TEXT
        );
    """)

    memory_db.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?);", [
        ("STU001", "Active Student 1", "Computer Science", 6, "ACTIVE"),
        ("STU002", "Active Student 2", "Computer Science", 6, "Active"),
        ("STU003", "Graduated Student", "Computer Science", 8, "GRADUATED"),
        ("STU004", "Withdrawn Student", "Computer Science", 2, "WITHDRAWN"),
        ("STU005", "Suspended Student", "Computer Science", 4, "INACTIVE"),
    ])

    audit = verify_and_count_student_populations(memory_db)
    assert audit.senior_count == 2
    assert audit.inactive_senior_count == 3


# =============================================================================
# 7. Incomplete Dataset and Safe Composer Answer Test
# =============================================================================
def test_composer_safe_non_total_reporting():
    """Verifies that when completeness cannot be established:
    - No exact total (1112) is manufactured.
    - No assumption of completeness is stated.
    - Both separately verified figures (16 and 1096) are reported.
    - An authoritative overall total is explained as unconfirmed.
    """
    real_conn = sqlite3.connect("data/database/institution.db")
    try:
        qres = count_total(conn=real_conn)
        ans_text, citations = compose_deterministic_answer(qres, "What is the total number of students?")

        # Must NOT manufacture 1112
        assert "1112" not in ans_text
        assert "Assuming these two populations are disjoint and complete" not in ans_text

        # Must report the two verified figures
        assert "16" in ans_text
        assert "1096" in ans_text
        assert "agg:v_students:count" in [c.record_id for c in citations]
        assert "agg:v_admitted_students:count" in [c.record_id for c in citations]

        # Must explain that total cannot currently be confirmed
        assert "An authoritative overall student total cannot currently be confirmed" in ans_text
    finally:
        real_conn.close()
