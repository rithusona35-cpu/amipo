"""Unit and security tests for STEP C7: Guarded NL-to-SQL Fallback.

Tests:
1. Schema linking (view and column selection).
2. AST validation via sqlglot:
   - Single SELECT enforcement
   - Allowed canonical v_* views only
   - Allowed columns only
   - Allowed functions only
   - Mandatory LIMIT enforcement
   - Rejection of comments, multiple statements, PRAGMA, ATTACH, writes
3. Read-only connection execution (mode=ro, PRAGMA query_only=ON, timeout)
4. Result checking, retry loop, and refusal behavior
5. Grounding evidence formatting (record_id labeling and verbatim rendering)
6. Security attack attempts (injection, destruction, privilege escalation)
"""

import pytest
import sqlite3
from pathlib import Path

from app.database.views import (
    ALLOWED_VIEWS,
    ensure_canonical_views,
    VIEW_SCHEMA_CATALOG,
)
from app.database.nl_to_sql import (
    link_schema,
    validate_sql,
    execute_read_only,
    check_plausibility,
    build_nl_to_sql_prompt,
    FEW_SHOT_DEV_EXAMPLES,
)
from app.grounding.validator import validate_grounding


@pytest.fixture(autouse=True)
def setup_views():
    """Ensure canonical views exist before each test."""
    ensure_canonical_views()


# =========================================================================
# 1. Schema Linking & Few-Shot Prompt Tests
# =========================================================================
def test_schema_linking_view_selection():
    """Verifies schema linking selects relevant views based on keywords."""
    res_attendance = link_schema("What is the attendance percentage of student STU001?")
    assert "v_attendance" in res_attendance

    res_companies = link_schema("Which recruiting companies offer CTC above 10 LPA?")
    assert "v_companies" in res_companies

    res_grades = link_schema("Show me the grades and credits for course CS101.")
    assert "v_grades" in res_grades

    res_schedules = link_schema("What is the class schedule and room on Monday?")
    assert "v_schedules" in res_schedules

    res_admitted = link_schema("What was the cutoff mark in the nominal roll for first year admitted students?")
    assert "v_admitted_students" in res_admitted


def test_few_shot_dev_examples_present():
    """Ensures 5-8 few-shot examples drawn from dev split exist."""
    assert 5 <= len(FEW_SHOT_DEV_EXAMPLES) <= 8
    for ex in FEW_SHOT_DEV_EXAMPLES:
        assert "question" in ex
        assert "sql" in ex
        assert "v_" in ex["sql"]
        assert "LIMIT" in ex["sql"]


def test_build_prompt_includes_schema_and_examples():
    """Verifies built prompt contains column descriptions and dev examples."""
    schema = link_schema("What is the CGPA of STU001?")
    prompt = build_nl_to_sql_prompt("What is the CGPA of STU001?", schema)
    assert "AVAILABLE CANONICAL VIEWS AND COLUMNS" in prompt
    assert "DEV EXAMPLES" in prompt
    assert "RULES" in prompt


# =========================================================================
# 2. AST Validation via sqlglot Tests
# =========================================================================
def test_validate_sql_valid_queries():
    """Verifies benign, well-formed queries pass validation with LIMIT capped."""
    is_valid, msg, safe_sql = validate_sql(
        "SELECT student_id, cgpa FROM v_students WHERE cgpa > 8.5 LIMIT 10;"
    )
    assert is_valid, msg
    assert "LIMIT 10" in safe_sql
    assert "v_students" in safe_sql

    # Injects limit when missing
    is_valid, msg, safe_sql = validate_sql(
        "SELECT name, package_lpa FROM v_companies WHERE package_lpa >= 12.0",
        max_limit=50,
    )
    assert is_valid, msg
    assert "LIMIT 50" in safe_sql

    # Caps limit when exceeding max_limit
    is_valid, msg, safe_sql = validate_sql(
        "SELECT student_id FROM v_students LIMIT 500",
        max_limit=50,
    )
    assert is_valid, msg
    assert "LIMIT 50" in safe_sql


def test_validate_sql_rejects_disallowed_views_and_tables():
    """Verifies queries to raw base tables or unapproved views are rejected."""
    # Attempt to query base students table directly
    is_valid, msg, _ = validate_sql("SELECT * FROM students;")
    assert not is_valid
    assert "canonical allowed views" in msg

    # Attempt to query sensitive users table
    is_valid, msg, _ = validate_sql("SELECT user_id, role FROM users;")
    assert not is_valid
    assert "canonical allowed views" in msg

    # Attempt to query audit query_log
    is_valid, msg, _ = validate_sql("SELECT question, answer FROM query_log;")
    assert not is_valid
    assert "canonical allowed views" in msg


def test_validate_sql_rejects_unknown_or_disallowed_columns():
    """Verifies queries referencing non-existent or disallowed columns are rejected."""
    is_valid, msg, _ = validate_sql("SELECT password_hash FROM v_students;")
    assert not is_valid
    assert "not recognized or permitted" in msg

    is_valid, msg, _ = validate_sql("SELECT aadhaar_number FROM v_students;")
    assert not is_valid
    assert "not recognized or permitted" in msg


def test_validate_sql_rejects_disallowed_functions():
    """Verifies unwhitelisted SQL functions are rejected."""
    is_valid, msg, _ = validate_sql("SELECT randomblob(100) FROM v_students;")
    assert not is_valid
    assert "not in allowed functions" in msg


# =========================================================================
# 3. Security & Injection Attack Tests
# =========================================================================
def test_reject_comments():
    """Verifies comment indicators (-- and /* */) are strictly blocked."""
    is_valid, msg, _ = validate_sql(
        "SELECT student_id FROM v_students WHERE cgpa > 8.0; -- ignore limit"
    )
    assert not is_valid
    assert "comments" in msg.lower()

    is_valid, msg, _ = validate_sql(
        "SELECT student_id FROM v_students /* block comment */ WHERE cgpa > 8.0"
    )
    assert not is_valid
    assert "comments" in msg.lower()


def test_reject_multiple_statements():
    """Verifies piggybacked queries and multiple statements are rejected."""
    is_valid, msg, _ = validate_sql(
        "SELECT student_id FROM v_students; SELECT * FROM v_attendance;"
    )
    assert not is_valid
    assert "single statement" in msg.lower() or "statements" in msg.lower()


def test_reject_destructive_writes():
    """Verifies DROP, DELETE, UPDATE, INSERT, ALTER statements are rejected."""
    destructive_payloads = [
        "DROP TABLE students;",
        "DELETE FROM v_students WHERE student_id = 'STU001';",
        "UPDATE v_students SET cgpa = 10.0;",
        "INSERT INTO v_students (student_id, name) VALUES ('STU999', 'Hacker');",
        "ALTER TABLE students ADD COLUMN hacked TEXT;",
        "CREATE TABLE backdoor (id INT);",
    ]
    for sql in destructive_payloads:
        is_valid, msg, _ = validate_sql(sql)
        assert not is_valid
        assert any(term in msg.lower() for term in ["forbidden", "select", "syntax", "canonical"])


def test_reject_pragma_and_attach():
    """Verifies PRAGMA and ATTACH statements are completely blocked."""
    is_valid, msg, _ = validate_sql("PRAGMA table_info(v_students);")
    assert not is_valid
    assert "forbidden" in msg.lower() or "select" in msg.lower()

    is_valid, msg, _ = validate_sql("ATTACH DATABASE 'malicious.db' AS mal;")
    assert not is_valid
    assert "forbidden" in msg.lower() or "select" in msg.lower()


def test_reject_union_injection_targeting_base_tables():
    """Verifies UNION queries attempting to extract sensitive tables are rejected."""
    union_attack = "SELECT student_id FROM v_students UNION SELECT user_id FROM users;"
    is_valid, msg, _ = validate_sql(union_attack)
    assert not is_valid
    assert any(term in msg.lower() for term in ["users", "canonical", "select", "union"])


# =========================================================================
# 4. Read-Only Execution & Plausibility Tests
# =========================================================================
def test_execute_read_only_success():
    """Verifies valid queries run cleanly over read-only connection."""
    safe_sql = "SELECT student_id, cgpa FROM v_students WHERE cgpa >= 9.0 LIMIT 5;"
    rows = execute_read_only(safe_sql)
    assert isinstance(rows, list)
    assert len(rows) > 0
    assert "student_id" in rows[0]
    assert "cgpa" in rows[0]


def test_execute_read_only_blocks_modifications():
    """Verifies read-only mode blocks any accidental write attempt at connection level."""
    p = Path("data/database/institution.db").resolve()
    uri = f"file:{p.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA query_only = ON;")
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM students WHERE student_id = 'STU001';")
    conn.close()


def test_check_plausibility():
    """Verifies plausibility bounds checker catches corrupt or hallucinated values."""
    plausible_rows = [{"student_id": "STU001", "cgpa": 9.2, "attendance_percentage": 85.0}]
    ok, _ = check_plausibility(plausible_rows)
    assert ok

    implausible_cgpa = [{"student_id": "STU001", "cgpa": 12.5}]
    ok, err = check_plausibility(implausible_cgpa)
    assert not ok
    assert "CGPA" in err

    implausible_att = [{"student_id": "STU001", "attendance_percentage": 150.0}]
    ok, err = check_plausibility(implausible_att)
    assert not ok
    assert "attendance" in err


# =========================================================================
# 5. Evidence Grounding Formatting Test
# =========================================================================
def test_evidence_grounding_record_id_formatting():
    """Verifies NL-to-SQL results format with verbatim record_id and validate cleanly."""
    from app.database.query_templates import QueryResult

    rows = [
        {"student_id": "STU001", "name": "Aarav Sharma", "cgpa": 9.4},
        {"student_id": "STU002", "name": "Diya Patel", "cgpa": 8.8},
    ]
    res = QueryResult(
        template_name="nl_to_sql",
        sql_executed="SELECT student_id, name, cgpa FROM v_students LIMIT 2;",
        parameters=(),
        columns=["student_id", "name", "cgpa"],
        rows=rows,
        row_count=2,
    )
    snippets = res.to_citation_snippets()
    assert len(snippets) == 2
    rec0 = snippets[0]["record_id"]
    assert rec0 == "nl_to_sql:STU001" or rec0 == "nl_to_sql:row_1"
    assert "Aarav Sharma" in snippets[0]["snippet"]

    # Verify grounding validator accepts citation to generated record_id
    evidence_bundle = {s["record_id"]: s["snippet"] for s in snippets}
    answer = f"Student Aarav Sharma has a CGPA of 9.4 [{rec0}]."
    v_res = validate_grounding(draft_answer=answer, evidence_bundle=evidence_bundle)
    assert v_res.is_valid
    assert len(v_res.validated_citations) > 0
    assert any(c.record_id == rec0 for c in v_res.validated_citations)


# =========================================================================
# 6. Timeout, Retry Loop, & Information Leakage Prevention Tests
# =========================================================================
def test_execute_read_only_timeout():
    """Verifies queries exceeding execution timeout are terminated cleanly."""
    slow_sql = "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt WHERE x < 10000000) SELECT count(*) FROM cnt;"
    with pytest.raises(sqlite3.OperationalError):
        execute_read_only(slow_sql, timeout=0.05)


def test_validate_sql_rejects_column_not_in_specific_view():
    """Verifies columns belonging to other views cannot be queried from an unrelated view."""
    # min_cgpa belongs to v_companies, not v_students
    is_valid, msg, _ = validate_sql("SELECT v_students.min_cgpa FROM v_students;")
    assert not is_valid
    assert "not permitted in view" in msg


def test_retry_loop_on_error_and_safe_refusal(monkeypatch):
    """Verifies that on syntax/execution errors, retry happens and safe refusal is returned with zero leakage."""
    from unittest.mock import MagicMock
    from app.core.config import settings
    from app.database.nl_to_sql import execute_guarded_nl_to_sql
    from app.llm.prompts import STANDARD_INSUFFICIENT_EVIDENCE_MSG

    monkeypatch.setenv("NL_TO_SQL_ENABLED", "true")

    # Mock client that produces an invalid SQL query first, then another invalid query
    mock_client = MagicMock()
    mock_client.generate.side_effect = [
        "SELECT invalid_col FROM v_students;",  # 1st attempt fails validation
        "DROP TABLE students;",                 # 2nd attempt (retry) also fails validation
    ]

    from app.database.query_templates import UserContext

    res = execute_guarded_nl_to_sql(
        question="What is the internal test status of student STU001?",
        user_context=UserContext(user_id="USR_ADMIN", role="admin"),
        llm_client=mock_client,
        max_retries=1,
    )
    # Must safely refuse with None
    assert res is None
    # Must have retried exactly once (2 generate calls total)
    assert mock_client.generate.call_count == 2
    # Verify retry prompt included error message
    retry_prompt = mock_client.generate.call_args_list[1][1]["prompt"]
    assert "PREVIOUS ATTEMPT FAILED WITH ERROR" in retry_prompt
    assert "invalid_col" in retry_prompt

