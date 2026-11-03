"""Tests for first-year admitted students nominal roll data loading and query templates."""

import sqlite3
from pathlib import Path
import pytest

from app.database.init_db import get_db_connection, init_schema, load_admitted_students
from app.database.query_templates import (
    query_admitted_students_summary,
    query_admitted_student_lookup,
)


@pytest.fixture
def test_admitted_db(tmp_path: Path):
    db_file = tmp_path / "test_admitted.db"
    init_schema(db_file)
    conn = get_db_connection(db_file)
    csv_file = Path("data/database/admitted_students_nominal_roll_2026_2027.csv")
    assert csv_file.exists(), "Admitted students CSV file must exist."
    count = load_admitted_students(conn, csv_file)
    yield conn, count
    conn.close()


def test_load_admitted_students_count(test_admitted_db):
    conn, count = test_admitted_db
    assert count == 1096
    cur = conn.execute("SELECT COUNT(*) FROM admitted_students;")
    assert cur.fetchone()[0] == 1096


def test_query_admitted_students_summary_all(test_admitted_db):
    conn, _ = test_admitted_db
    res = query_admitted_students_summary(conn=conn)
    assert res.row_count > 0
    total = sum(r["total_admitted"] for r in res.rows)
    assert total == 1096


def test_query_admitted_students_summary_branch_filter(test_admitted_db):
    conn, _ = test_admitted_db
    res = query_admitted_students_summary(branch="CSE", conn=conn)
    assert res.row_count == 1
    row = res.rows[0]
    assert row["branch"] == "CSE"
    assert row["total_admitted"] == 183
    assert row["average_cutoff"] > 180.0
    assert row["average_cgpa"] > 8.0


def test_query_admitted_student_lookup(test_admitted_db):
    conn, _ = test_admitted_db
    res = query_admitted_student_lookup("STU_2026_0001", conn=conn)
    assert res.row_count == 1
    row = res.rows[0]
    assert row["student_id"] == "STU_2026_0001"
    assert "AISHWARYA" in row["student_name"]
    assert row["branch"] == "MECH"
    assert "@institution.edu" in row["email"]
    assert row["technical_skills"] != ""
