"""Unit and integration tests for STEP HYGIENE requirements.

Verifies:
1. Primary key record IDs (no positional row numbers, unique primary keys, agg:<view>:<measure> format).
2. Canonical snippets (field=value formatting, verbatim chunk snippets cut at sentence boundaries, [Metadata: ...] stripped).
3. Scope line formatting and cleaned user-facing phrasing (real tables/files, no internal jargon).
4. Evidence-driven route badges (DATABASE_QUERY vs DOCUMENT_QUERY vs HYBRID_QUERY).
5. "Verified Sources" vs "Sources (partial)" grounding logic.
"""

import re
import pytest
from app.database.query_templates import (
    get_db_connection,
    query_student_by_id,
    query_student_grades,
    query_student_attendance,
    query_count_total,
    query_top_students,
    QueryResult,
)
from app.models.schemas import AskRequest, AskResponse, SourceCitation
from app.core.orchestrator import _finalize_response
from ui.app import parse_citation, check_sources_coverage, determine_route


# ==============================================================================
# RULE 1: Primary Key Record IDs
# ==============================================================================

def test_primary_key_record_ids():
    conn = get_db_connection()
    try:
        # 1. Students profile
        res_stu = query_student_by_id("STU001", conn=conn)
        snips_stu = res_stu.to_citation_snippets()
        assert len(snips_stu) == 1
        assert snips_stu[0]["record_id"] == "students:STU001"
        assert ":row_" not in snips_stu[0]["record_id"]

        # 2. Student skills
        res_skills = QueryResult(
            template_name="student_skills",
            sql_executed="SELECT student_id, skill, proficiency_level FROM student_skills WHERE student_id = ?",
            parameters=("STU001",),
            columns=["student_id", "skill", "proficiency_level"],
            rows=[{"student_id": "STU001", "skill": "Python", "proficiency_level": "Advanced"}],
            row_count=1,
        )
        snips_skills = res_skills.to_citation_snippets()
        assert len(snips_skills) > 0
        for s in snips_skills:
            assert s["record_id"] == "student_skills:STU001:Python"
            assert ":row_" not in s["record_id"]

        # 3. Student grades
        res_grades = query_student_grades("STU001", "CS301", conn=conn)
        snips_grades = res_grades.to_citation_snippets()
        assert len(snips_grades) == 1
        assert snips_grades[0]["record_id"] == "grades:STU001:CS301"
        assert ":row_" not in snips_grades[0]["record_id"]

        # 4. Student attendance
        res_att = query_student_attendance("STU001", conn=conn)
        snips_att = res_att.to_citation_snippets()
        assert len(snips_att) >= 1
        assert snips_att[0]["record_id"].startswith("attendance:STU001:")
        assert ":row_" not in snips_att[0]["record_id"]

        # 5. Computed aggregate numbers
        res_tot = query_count_total(conn=conn)
        snips_tot = res_tot.to_citation_snippets()
        assert len(snips_tot) == 2
        assert snips_tot[0]["record_id"] == "agg:v_students:count"
        assert snips_tot[1]["record_id"] == "agg:v_admitted_students:count"
    finally:
        conn.close()


# ==============================================================================
# RULE 2: Canonical Snippets and Chunk Sentence Boundaries
# ==============================================================================

def test_canonical_snippets_formatting():
    conn = get_db_connection()
    try:
        res = query_student_by_id("STU001", conn=conn)
        snips = res.to_citation_snippets()
        snippet_text = snips[0]["snippet"]
        # Must be canonical "field=value; field=value"
        parts = snippet_text.split("; ")
        assert len(parts) >= 3
        for p in parts:
            assert "=" in p
            field, val = p.split("=", 1)
            assert field.strip() != ""
            assert val.strip() != ""
    finally:
        conn.close()


def test_chunk_snippets_strip_metadata_and_sentence_bound():
    chunk_raw = (
        "[Metadata: file=attendance_policy.txt page=1 chunk=2] "
        "Every student must maintain 75% attendance. Condonation is permitted up to 65%. "
        "Failure to achieve this leads to course detention."
    )
    resp = AskResponse(
        answer="Students need 75% attendance.",
        sources=[SourceCitation(record_id="attendance_policy_p1_c2", snippet=chunk_raw)],
        confidence=0.95,
        query_type="DOCUMENT_QUERY",
    )
    final_resp = _finalize_response(resp, 0.0, {})
    snip = final_resp.sources[0].snippet

    # [Metadata: ...] must be stripped
    assert "[Metadata:" not in snip
    # Snippet must end on a sentence boundary or word boundary, not mid-word
    assert snip.endswith((".", "!", "?")) or snip.endswith("detention.")


# ==============================================================================
# RULE 3: Scope Line and User-Facing Phrasing
# ==============================================================================

def test_scope_line_real_source():
    # Database primary key
    scope_db = parse_citation("students:STU001", "name=Aarav Sharma")
    assert scope_db["scope"] == "Table: students (Key: STU001)"

    # Aggregate view
    scope_agg = parse_citation("agg:v_students:count", "16 students")
    assert scope_agg["scope"] == "View: v_students (Aggregate: count)"

    # Document chunk
    scope_doc = parse_citation("attendance_policy_2024_p1_c1", "minimum of 75%")
    assert "attendance_policy_2024" in scope_doc["scope"]
    assert "Page 1" in scope_doc["scope"]


def test_no_internal_wording():
    conn = get_db_connection()
    try:
        from app.core.composer import compose_deterministic_answer
        res_top = query_top_students(conn=conn, n=5)
        ans, _ = compose_deterministic_answer(res_top, "show top students")
        # Must say "Showing the first 5 of 16", never "Top 5 students"
        assert "Showing the first 5 of 16 students" in ans
        assert "Top 5 students" not in ans
        assert "per contract cap" not in ans
        assert "matching the requested criteria" not in ans
    finally:
        conn.close()


# ==============================================================================
# RULE 4: Evidence-Driven Route Badges
# ==============================================================================

def test_route_badge_reflects_actual_evidence():
    # Only database records -> DATABASE_QUERY
    r_db = _finalize_response(
        AskResponse(
            answer="Student CGPA is 9.4.",
            sources=[SourceCitation(record_id="students:STU001", snippet="cgpa=9.4")],
            confidence=0.95,
            query_type="UNKNOWN",
        ),
        0.0,
        {},
    )
    assert r_db.query_type == "DATABASE_QUERY"

    # UI determine_route test
    badge_db = determine_route([{"record_id": "students:STU001", "snippet": "cgpa=9.4"}], 0.95, "Student CGPA is 9.4.")
    assert "DATABASE" in badge_db["type"]
    assert "DATABASE_QUERY" in badge_db["label"]

    # Only document chunks -> DOCUMENT_QUERY
    r_doc = _finalize_response(
        AskResponse(
            answer="Attendance threshold is 75%.",
            sources=[SourceCitation(record_id="attendance_policy_p1_c1", snippet="minimum of 75%")],
            confidence=0.95,
            query_type="UNKNOWN",
        ),
        0.0,
        {},
    )
    assert r_doc.query_type == "DOCUMENT_QUERY"

    badge_doc = determine_route([{"record_id": "attendance_policy_p1_c1", "snippet": "minimum of 75%"}], 0.95, "Attendance threshold is 75%.")
    assert "DOCUMENT" in badge_doc["type"]
    assert "DOCUMENT_QUERY" in badge_doc["label"]

    # Both database and document chunks -> HYBRID_QUERY
    r_hyb = _finalize_response(
        AskResponse(
            answer="Student STU001 has 80% attendance which exceeds the 75% threshold.",
            sources=[
                SourceCitation(record_id="attendance:STU001:CS301", snippet="attendance_percentage=80"),
                SourceCitation(record_id="attendance_policy_p1_c1", snippet="minimum of 75%"),
            ],
            confidence=0.95,
            query_type="UNKNOWN",
        ),
        0.0,
        {},
    )
    assert r_hyb.query_type == "HYBRID_QUERY"

    badge_hyb = determine_route([
        {"record_id": "attendance:STU001:CS301", "snippet": "attendance_percentage=80"},
        {"record_id": "attendance_policy_p1_c1", "snippet": "minimum of 75%"},
    ], 0.95, "Student STU001 has 80% attendance which exceeds the 75% threshold.")
    assert "HYBRID" in badge_hyb["type"]
    assert "HYBRID_QUERY" in badge_hyb["label"]


# ==============================================================================
# RULE 5: "Verified Sources" vs "Sources (partial)" Grounding
# ==============================================================================

def test_verified_sources_labeling():
    # All numbers cited -> Verified Sources
    is_valid, reason = check_sources_coverage(
        answer="The minimum required attendance is 75% and detention threshold is 65%.",
        sources=[{"record_id": "doc:1", "snippet": "75% minimum, 65% detention"}],
    )
    assert is_valid is True
    assert "fully covered" in reason

    # Number not cited -> Sources (partial)
    is_valid_partial, reason_p = check_sources_coverage(
        answer="The student scored 98% on the exam.",
        sources=[{"record_id": "doc:1", "snippet": "Exam details for student"}],
    )
    assert is_valid_partial is False
    assert "98" in reason_p
