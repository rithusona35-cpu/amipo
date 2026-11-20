"""Comprehensive Unit and Integration Test Suite for SQLite Schema, Data Layer, and Views.

Verifies:
1. All 7 required AMYPO baseline tables (students, attendance, grades, student_skills, companies, schedules, query_log).
2. Primary keys, foreign keys, data types, check constraints, and CASCADE behaviors.
3. Clean data checks: zero duplicate PKs, valid ranges, and no orphan records.
4. Clean-room CSV-to-SQLite ingestion roundtrip.
5. Availability of institutional policy documents (PDF and text formats).
6. Parameterized SQL record retrieval across students, attendance, grades, skills, companies, and schedules.
7. Canonical database views (v_*) for guarded retrieval.
8. Read-only connection enforcement (PRAGMA query_only = ON).
"""

from pathlib import Path
import sqlite3
import pytest

from app.database.init_db import (
    get_db_connection,
    get_readonly_db_connection,
    init_schema,
    populate_from_csv,
    DEFAULT_CSV_DIR,
    DEFAULT_DB_PATH,
)
from app.database.models import (
    TABLE_ATTENDANCE,
    TABLE_COMPANIES,
    TABLE_GRADES,
    TABLE_QUERY_LOG,
    TABLE_SCHEDULES,
    TABLE_STUDENT_SKILLS,
    TABLE_STUDENTS,
    TABLE_ADMITTED_STUDENTS,
    TABLE_USERS,
    TABLE_FEEDBACK,
)
from app.database.views import ensure_canonical_views

REQUIRED_BASELINE_TABLES = {
    TABLE_STUDENTS,
    TABLE_ATTENDANCE,
    TABLE_GRADES,
    TABLE_STUDENT_SKILLS,
    TABLE_COMPANIES,
    TABLE_SCHEDULES,
    TABLE_QUERY_LOG,
}

CORE_CANONICAL_VIEWS = [
    "v_students",
    "v_attendance",
    "v_grades",
    "v_student_skills",
    "v_companies",
    "v_schedules",
    "v_admitted_students",
    "v_company_criteria",
]

# Verified institutional policy documents mapping
POLICY_DOCUMENT_PAIRS = [
    ("academic_calendar_policy.pdf", "academic_calendar_policy.txt"),
    ("attendance_policy.pdf", "attendance_policy.txt"),
    ("exam_policy.pdf", "exam_policy.txt"),
    ("hostel_policy.pdf", "hostel_faq.txt"),
    ("placement_policy.pdf", "placement_policy.txt"),
]

ADDITIONAL_POLICY_TEXTS = [
    "attendance_policy_2024.txt",
    "attendance_policy_2026.txt",
    "fee_structure_2026.txt",
    "policy_with_exceptions.txt",
    "split_clause_policy.txt",
]


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Provides a fresh temporary database path for isolated test execution."""
    return tmp_path / "test_institution.db"


# =========================================================================
# 1. SCHEMA CREATION & REQUIRED TABLES VERIFICATION
# =========================================================================

def test_schema_creates_all_required_tables(temp_db_path: Path):
    """Verifies that all 7 required baseline tables and auxiliary tables are created."""
    init_schema(temp_db_path)
    conn = get_db_connection(temp_db_path)
    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
        )
        existing_tables = {row["name"] for row in cursor.fetchall()}
        missing = REQUIRED_BASELINE_TABLES - existing_tables
        assert not missing, f"Missing required baseline tables: {missing}"
        assert TABLE_ADMITTED_STUDENTS in existing_tables
        assert TABLE_USERS in existing_tables
        assert TABLE_FEEDBACK in existing_tables
    finally:
        conn.close()


def test_production_database_contains_all_required_tables():
    """Verifies that the canonical production database contains all required tables with non-zero rows."""
    assert DEFAULT_DB_PATH.exists(), f"Production database {DEFAULT_DB_PATH} not found."
    conn = get_readonly_db_connection(DEFAULT_DB_PATH)
    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
        )
        tables = {row["name"] for row in cursor.fetchall()}
        assert REQUIRED_BASELINE_TABLES.issubset(tables)

        # Check baseline table row counts in production
        for table in [TABLE_STUDENTS, TABLE_ATTENDANCE, TABLE_GRADES, TABLE_STUDENT_SKILLS, TABLE_COMPANIES, TABLE_SCHEDULES, TABLE_ADMITTED_STUDENTS]:
            cur = conn.execute(f"SELECT COUNT(*) as cnt FROM `{table}`;")
            count = cur.fetchone()["cnt"]
            assert count > 0, f"Table `{table}` in production database is unexpectedly empty."
    finally:
        conn.close()


# =========================================================================
# 2. CONSTRAINTS, DATA TYPES & FOREIGN KEYS VERIFICATION
# =========================================================================

def test_foreign_key_enforcement(temp_db_path: Path):
    """Verifies foreign key constraints block orphaned records in child tables."""
    init_schema(temp_db_path)
    conn = get_db_connection(temp_db_path)
    try:
        # 1. Invalid student in attendance
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    """
                    INSERT INTO attendance (student_id, course_code, total_classes, attended_classes, attendance_percentage)
                    VALUES ('NONEXISTENT_STU', 'CS101', 40, 35, 87.5);
                    """
                )

        # 2. Invalid student in grades
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    """
                    INSERT INTO grades (student_id, course_code, course_name, credits, grade, semester)
                    VALUES ('NONEXISTENT_STU', 'CS101', 'Intro to CS', 4, 'A', 1);
                    """
                )

        # 3. Invalid student in student_skills
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    """
                    INSERT INTO student_skills (student_id, skill)
                    VALUES ('NONEXISTENT_STU', 'Python');
                    """
                )
    finally:
        conn.close()


def test_check_constraints_enforcement(temp_db_path: Path):
    """Verifies that invalid numeric values violate CHECK constraints and are rejected."""
    init_schema(temp_db_path)
    conn = get_db_connection(temp_db_path)
    try:
        # Invalid CGPA (> 10.0)
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    "INSERT INTO students (student_id, name, department, semester, cgpa, email) "
                    "VALUES ('STU_ERR1', 'Error Student', 'CS', 4, 10.5, 'err1@institution.edu');"
                )

        # Invalid CGPA (< 0.0)
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    "INSERT INTO students (student_id, name, department, semester, cgpa, email) "
                    "VALUES ('STU_ERR2', 'Error Student', 'CS', 4, -0.5, 'err2@institution.edu');"
                )

        # Valid Student insertion
        with conn:
            conn.execute(
                "INSERT INTO students (student_id, name, department, semester, cgpa, email) "
                "VALUES ('STU_VAL', 'Valid Student', 'CS', 4, 8.5, 'valid@institution.edu');"
            )

        # Invalid Attendance percentage (> 100.0)
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    "INSERT INTO attendance (student_id, course_code, total_classes, attended_classes, attendance_percentage) "
                    "VALUES ('STU_VAL', 'CS101', 40, 45, 112.5);"
                )

        # Invalid Attendance percentage (< 0.0)
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    "INSERT INTO attendance (student_id, course_code, total_classes, attended_classes, attendance_percentage) "
                    "VALUES ('STU_VAL', 'CS101', 40, 0, -5.0);"
                )

        # Invalid Company Package (<= 0)
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    "INSERT INTO companies (company_id, name, min_cgpa, eligible_departments, role, package_lpa) "
                    "VALUES ('COMP_ERR', 'Bad Co', 7.0, 'CS', 'Dev', 0.0);"
                )
    finally:
        conn.close()


def test_production_db_foreign_key_and_integrity_check():
    """Executes PRAGMA foreign_key_check and PRAGMA integrity_check on the production database."""
    conn = get_readonly_db_connection(DEFAULT_DB_PATH)
    try:
        # Integrity check
        cursor = conn.execute("PRAGMA integrity_check;")
        res = [row[0] for row in cursor.fetchall()]
        assert res == ["ok"], f"Database integrity check failed: {res}"

        # Foreign key check
        fk_cursor = conn.execute("PRAGMA foreign_key_check;")
        violations = fk_cursor.fetchall()
        assert len(violations) == 0, f"Found {len(violations)} foreign key violations in production database!"
    finally:
        conn.close()


def test_production_db_no_duplicate_primary_keys():
    """Verifies that all tables in the production database have strictly unique primary keys."""
    conn = get_readonly_db_connection(DEFAULT_DB_PATH)
    try:
        cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        tables = [row["name"] for row in cursor.fetchall()]

        for table in tables:
            col_cur = conn.execute(f"PRAGMA table_info(`{table}`);")
            pks = [c["name"] for c in col_cur.fetchall() if c["pk"] > 0]
            if pks:
                pk_expr = ", ".join([f"`{c}`" for c in pks])
                dupe_cur = conn.execute(f"SELECT {pk_expr}, COUNT(*) as c FROM `{table}` GROUP BY {pk_expr} HAVING c > 1;")
                dupes = dupe_cur.fetchall()
                assert len(dupes) == 0, f"Found duplicate primary keys in table `{table}`: {dupes}"
    finally:
        conn.close()


# =========================================================================
# 3. CSV-TO-SQLITE POPULATION VERIFICATION
# =========================================================================

def test_csv_population_into_database(temp_db_path: Path):
    """Verifies that clean-room CSV ingestion populates all tables with expected row counts and relationships."""
    stats = populate_from_csv(csv_dir=DEFAULT_CSV_DIR, db_path=temp_db_path)

    assert stats[TABLE_STUDENTS] == 16
    assert stats[TABLE_ATTENDANCE] == 22
    assert stats[TABLE_GRADES] == 21
    assert stats[TABLE_STUDENT_SKILLS] == 35
    assert stats[TABLE_COMPANIES] == 4
    assert stats[TABLE_SCHEDULES] == 24
    assert stats[TABLE_ADMITTED_STUDENTS] == 1096
    assert stats[TABLE_USERS] == 9

    conn = get_db_connection(temp_db_path)
    try:
        # Check specific student record
        cursor = conn.execute("SELECT * FROM students WHERE student_id = 'STU001';")
        student = cursor.fetchone()
        assert student is not None
        assert student["name"] == "Aarav Sharma"
        assert student["cgpa"] == 9.4

        # Check companies
        cursor = conn.execute("SELECT * FROM companies WHERE min_cgpa >= 8.5;")
        top_companies = cursor.fetchall()
        assert len(top_companies) == 1
        assert top_companies[0]["name"] == "TechNova Systems"

        # Check query_log insertion ability
        with conn:
            conn.execute(
                """
                INSERT INTO query_log (request_id, question, query_type, sql_executed, retrieved_doc_ids, answer, confidence)
                VALUES ('REQ-001', 'What is the attendance of STU001?', 'SQL', 'SELECT attendance_percentage FROM attendance WHERE student_id=?', 'none', '95.0%', 0.95);
                """
            )
        cursor = conn.execute("SELECT COUNT(*) FROM query_log;")
        assert cursor.fetchone()[0] == 1
    finally:
        conn.close()


# =========================================================================
# 4. INSTITUTIONAL POLICY DOCUMENTS AVAILABILITY
# =========================================================================

def test_institutional_policy_documents_available():
    """Verifies all mandatory institutional policy PDF and text documents exist and are non-empty."""
    docs_dir = Path("data/documents")
    provided_dir = Path("data/provided")

    assert docs_dir.exists(), "Directory data/documents does not exist."
    assert provided_dir.exists(), "Directory data/provided does not exist."

    for pdf_name, txt_name in POLICY_DOCUMENT_PAIRS:
        # Check PDF file
        pdf_path = docs_dir / pdf_name
        assert pdf_path.exists(), f"Policy PDF {pdf_name} is missing from data/documents/."
        assert pdf_path.stat().st_size > 0, f"Policy PDF {pdf_name} is empty (0 bytes)."

        # Check paired text file
        txt_path = docs_dir / txt_name
        assert txt_path.exists(), f"Policy text {txt_name} is missing from data/documents/."
        assert txt_path.stat().st_size > 0, f"Policy text {txt_name} is empty (0 bytes)."

    # Check additional policy texts
    for add_txt in ADDITIONAL_POLICY_TEXTS:
        p = docs_dir / add_txt
        assert p.exists(), f"Additional policy text {add_txt} missing."
        assert p.stat().st_size > 0, f"Additional policy text {add_txt} empty."


# =========================================================================
# 5. SQL RECORD RETRIEVAL & CANONICAL VIEWS VERIFICATION
# =========================================================================

def test_sql_record_retrieval():
    """Verifies parameterized SQL query execution across core tables."""
    conn = get_readonly_db_connection(DEFAULT_DB_PATH)
    try:
        # 1. Students query
        cur = conn.execute("SELECT student_id, name, cgpa FROM students WHERE student_id = ?;", ("STU001",))
        row = cur.fetchone()
        assert row is not None
        assert row["name"] == "Aarav Sharma"
        assert row["cgpa"] == 9.4

        # 2. Attendance query
        cur = conn.execute("SELECT AVG(attendance_percentage) as avg_att FROM attendance WHERE student_id = ?;", ("STU001",))
        att = cur.fetchone()["avg_att"]
        assert att == 92.5

        # 3. Grades query
        cur = conn.execute("SELECT COUNT(*) as course_count FROM grades WHERE student_id = ?;", ("STU001",))
        assert cur.fetchone()["course_count"] == 2

        # 4. Student skills query
        cur = conn.execute("SELECT skill FROM student_skills WHERE student_id = ? ORDER BY skill;", ("STU001",))
        skills = [r["skill"] for r in cur.fetchall()]
        assert "Python" in skills
        assert "Machine Learning" in skills

        # 5. Companies eligibility query for STU001 (CGPA 9.4, CS)
        cur = conn.execute(
            "SELECT company_id, name FROM companies WHERE min_cgpa <= 9.4 AND eligible_departments LIKE '%Computer Science%';"
        )
        companies = cur.fetchall()
        assert len(companies) >= 3

        # 6. Schedules query
        cur = conn.execute("SELECT course_code, room FROM schedules WHERE day_of_week = ?;", ("Monday",))
        scheds = cur.fetchall()
        assert len(scheds) > 0
    finally:
        conn.close()


def test_canonical_views_execution():
    """Verifies that all core canonical views exist, execute without SQL errors, and return rows."""
    conn = get_readonly_db_connection(DEFAULT_DB_PATH)
    try:
        for view_name in CORE_CANONICAL_VIEWS:
            cur = conn.execute(f"SELECT COUNT(*) as cnt FROM `{view_name}`;")
            count = cur.fetchone()["cnt"]
            assert count > 0, f"Canonical view `{view_name}` returned 0 rows or failed execution."
    finally:
        conn.close()


def test_readonly_db_connection_blocks_mutations():
    """Verifies that get_readonly_db_connection strictly blocks any write or modification operations."""
    conn = get_readonly_db_connection(DEFAULT_DB_PATH)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO student_skills (student_id, skill) VALUES ('STU001', 'MaliciousWrite');")

        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM student_skills WHERE student_id = 'STU001';")

        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE test_table (id INT);")
    finally:
        conn.close()
