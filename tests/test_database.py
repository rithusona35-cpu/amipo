"""Unit and integration tests for SQLite schema and data loader."""

from pathlib import Path
import sqlite3
import pytest

from app.database.init_db import (
    get_db_connection,
    init_schema,
    populate_from_csv,
    DEFAULT_CSV_DIR,
)
from app.database.models import (
    TABLE_ATTENDANCE,
    TABLE_COMPANIES,
    TABLE_GRADES,
    TABLE_QUERY_LOG,
    TABLE_SCHEDULES,
    TABLE_STUDENT_SKILLS,
    TABLE_STUDENTS,
)

EXPECTED_TABLES = {
    TABLE_STUDENTS,
    TABLE_ATTENDANCE,
    TABLE_GRADES,
    TABLE_STUDENT_SKILLS,
    TABLE_COMPANIES,
    TABLE_SCHEDULES,
    TABLE_QUERY_LOG,
}


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Provides a clean temporary database path for isolated test runs."""
    return tmp_path / "test_institution.db"


def test_schema_creates_all_seven_tables(temp_db_path: Path):
    """Verifies all 7 required tables are created in the database."""
    init_schema(temp_db_path)
    conn = get_db_connection(temp_db_path)
    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
        )
        existing_tables = {row["name"] for row in cursor.fetchall()}
        assert EXPECTED_TABLES.issubset(existing_tables), f"Missing tables: {EXPECTED_TABLES - existing_tables}"
    finally:
        conn.close()


def test_foreign_key_enforcement(temp_db_path: Path):
    """Verifies foreign key constraints block orphaned records."""
    init_schema(temp_db_path)
    conn = get_db_connection(temp_db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    """
                    INSERT INTO attendance (student_id, course_code, total_classes, attended_classes, attendance_percentage)
                    VALUES ('NONEXISTENT_STUDENT', 'CS101', 40, 35, 87.5);
                    """
                )
    finally:
        conn.close()


def test_cgpa_check_constraint(temp_db_path: Path):
    """Verifies that invalid CGPA values (<0 or >10) are rejected."""
    init_schema(temp_db_path)
    conn = get_db_connection(temp_db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            with conn:
                conn.execute(
                    """
                    INSERT INTO students (student_id, name, department, semester, cgpa, email)
                    VALUES ('STU_INV', 'Invalid CGPA', 'Computer Science', 6, 11.5, 'invalid@institution.edu');
                    """
                )
    finally:
        conn.close()


def test_csv_population_into_database(temp_db_path: Path):
    """Verifies CSV ingestion loads expected row counts and column types."""
    stats = populate_from_csv(csv_dir=DEFAULT_CSV_DIR, db_path=temp_db_path)

    assert stats[TABLE_STUDENTS] >= 15
    assert stats[TABLE_ATTENDANCE] >= 15
    assert stats[TABLE_GRADES] >= 15
    assert stats[TABLE_STUDENT_SKILLS] >= 15
    assert stats[TABLE_COMPANIES] >= 3
    assert stats[TABLE_SCHEDULES] >= 5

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
        assert len(top_companies) >= 1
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


def test_production_db_file_validity():
    """Verifies that data/database/institution.db has all tables and records loaded."""
    prod_db = Path("data/database/institution.db")
    assert prod_db.exists(), "Production database file data/database/institution.db was not found."

    conn = get_db_connection(prod_db)
    try:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
        )
        existing_tables = {row["name"] for row in cursor.fetchall()}
        assert EXPECTED_TABLES.issubset(existing_tables)

        for table in [TABLE_STUDENTS, TABLE_ATTENDANCE, TABLE_GRADES, TABLE_COMPANIES, TABLE_SCHEDULES]:
            cursor = conn.execute(f"SELECT COUNT(*) FROM {table};")
            count = cursor.fetchone()[0]
            assert count > 0, f"Table {table} has no rows in production database."
    finally:
        conn.close()
