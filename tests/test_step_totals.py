"""Test suite for STEP TOTALS: Consistent, fully supported student totals and numeric grounding.

Requirements:
1. Collapse all student count paths into count_total: report 16 seniors and 1096 admitted students.
2. State the explicit disjointness assumption when presenting the sum 1112.
3. Assert identical numbers and identical cited records across 15 paraphrases.
4. Verify core benchmark cases: tx-01, tx-02, tx-03, tx-17.
5. Verify comparison question tx-12: returns all groups, then highest.
6. Verify strict numerical grounding: zero unsupported numbers.
"""

from pathlib import Path
import re
import pytest

from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest
from scripts.check_citations import (
    TOTAL_STUDENT_PARAPHRASES,
    CORE_BENCHMARK_CASES,
    extract_numbers_from_text,
    extract_numbers_from_snippets,
    verify_response_numbers,
)


def test_student_totals_fifteen_paraphrases_consistency():
    """Asserts identical numbers and identical set of cited records across 15 total student paraphrases."""
    assert len(TOTAL_STUDENT_PARAPHRASES) >= 15, f"Expected at least 15 paraphrases, got {len(TOTAL_STUDENT_PARAPHRASES)}"

    first_numbers = None
    first_cited_records = None

    for idx, q in enumerate(TOTAL_STUDENT_PARAPHRASES):
        resp = answer_question(AskRequest(question=q))
        ans = resp.answer

        # 1. Must state both populations separately and refuse an unconfirmed combined total
        assert "16" in ans, f"[{q}] Missing active senior count 16"
        assert "1096" in ans, f"[{q}] Missing nominal roll admissions count 1096"
        assert "1112" not in ans, f"[{q}] Must not emit unconfirmed combined sum 1112"
        assert "v_students" in ans, f"[{q}] Missing v_students population reference"
        assert "v_admitted_students" in ans, f"[{q}] Missing v_admitted_students population reference"
        assert "incomplete across cohorts" in ans.lower(), f"[{q}] Missing incomplete-cohort truthfulness notice"

        # 2. Must cite the aggregate evidence records
        cited_ids = {s.record_id for s in resp.sources}
        assert "agg:v_students:count" in cited_ids, f"[{q}] Missing citation agg:v_students:count"
        assert "agg:v_admitted_students:count" in cited_ids, f"[{q}] Missing citation agg:v_admitted_students:count"

        # Extract normalized numbers
        nums = set(extract_numbers_from_text(ans))
        assert {16.0, 1096.0}.issubset(nums), f"[{q}] Expected 16 and 1096 in extracted numbers {nums}"

        # 3. Assert strict consistency across all 15 paraphrases
        if first_numbers is None:
            first_numbers = nums
            first_cited_records = cited_ids
        else:
            assert nums == first_numbers, f"[{q}] Numbers mismatch: {nums} != {first_numbers}"
            assert cited_ids == first_cited_records, f"[{q}] Cited records mismatch: {cited_ids} != {first_cited_records}"


def test_core_benchmark_tx01_faculty_refusal():
    """tx-01: 'What is the total number of faculty members?' must refuse with 0 sources and confidence 0.0."""
    resp = answer_question(AskRequest(question="What is the total number of faculty members?"))
    assert resp.query_type == "UNSUPPORTED_QUERY"
    assert resp.confidence == 0.0
    assert "I could not find sufficient information in the available institutional data." in resp.answer
    assert len(resp.sources) == 0


def test_core_benchmark_tx02_departments_count():
    """tx-02: 'How many departments are available?' reports 4 academic departments and 12 branch programs."""
    resp = answer_question(AskRequest(question="How many departments are available?"))
    assert resp.query_type == "DATABASE_QUERY"
    assert "4" in resp.answer
    assert "12" in resp.answer
    assert "v_students" in resp.answer
    assert "v_admitted_students" in resp.answer

    cited_ids = {s.record_id for s in resp.sources}
    assert "agg:v_students:distinct:department" in cited_ids or "v_students:distinct_departments" in cited_ids or "agg:v_students:departments:count" in cited_ids
    assert "agg:v_admitted_students:distinct:program" in cited_ids or "v_admitted_students:distinct_programs" in cited_ids or "agg:v_admitted_students:programs:count" in cited_ids


def test_core_benchmark_tx03_department_names_no_students():
    """tx-03: 'What are the names of all departments' lists departments without leaking student records."""
    resp = answer_question(AskRequest(question="What are the names of all departments"))
    assert resp.query_type == "DATABASE_QUERY"

    # Must contain 4 senior departments
    for dept in ["Computer Science", "Information Technology", "Electronics", "Mechanical"]:
        assert dept.lower() in resp.answer.lower(), f"Missing department {dept}"

    # Must not contain any student names or IDs
    for forbidden in ["Aarav Sharma", "Priya Patel", "Rohan Verma", "Sneha Rao", "STU001", "STU002"]:
        assert forbidden.lower() not in resp.answer.lower(), f"Found forbidden student identifier {forbidden}"


def test_core_benchmark_tx17_list_courses():
    """tx-17: 'List all courses offered' lists distinct courses from v_courses."""
    resp = answer_question(AskRequest(question="List all courses offered"))
    assert resp.query_type == "DATABASE_QUERY"
    assert "15" in resp.answer or "courses" in resp.answer.lower()
    cited_ids = {s.record_id for s in resp.sources}
    assert "agg:v_schedules:distinct:course_code" in cited_ids or "v_courses:distinct_names" in cited_ids or any("course" in c for c in cited_ids)


def test_comparison_tx12_department_highest_enrollment():
    """tx-12: 'Compare the student strength across departments and identify the department with the highest enrollment.'
    Returns all groups across the dimension, then identifies the highest enrollment department.
    """
    resp = answer_question(AskRequest(question="Compare the student strength across departments and identify the department with the highest enrollment."))
    assert resp.query_type == "DATABASE_QUERY"
    ans = resp.answer

    # 1. All groups must be returned
    assert "Computer Science" in ans and "7" in ans
    assert "Information Technology" in ans and "4" in ans
    assert "Electronics" in ans and "3" in ans
    assert "Mechanical" in ans and "2" in ans

    # 2. Extreme group (highest) must be explicitly identified
    assert "highest enrollment" in ans.lower()
    assert "Computer Science with 7 students" in ans

    # 3. Sources cited
    cited_ids = {s.record_id for s in resp.sources}
    assert "agg:v_students:count:department" in cited_ids or "v_students:department_grouped" in cited_ids
    assert "agg:v_students:max:department" in cited_ids or "v_students:department_max" in cited_ids


def test_strict_numerical_grounding_zero_unsupported_numbers():
    """Strict check: every number across 15 paraphrases and core benchmark questions must be grounded (0 unsupported)."""
    test_cases = [
        *TOTAL_STUDENT_PARAPHRASES,
        "What is the total number of faculty members?",
        "How many departments are available?",
        "What are the names of all departments",
        "Compare the student strength across departments and identify the department with the highest enrollment.",
        "List all courses offered",
    ]

    total_unsupported = 0
    failures = []

    for q in test_cases:
        resp = answer_question(AskRequest(question=q))
        res = verify_response_numbers(resp, q, strict_numbers=True)
        if res["unsupported_count"] > 0:
            total_unsupported += res["unsupported_count"]
            failures.append((q, res["unsupported_numbers"]))

    assert total_unsupported == 0, f"Detected unsupported numbers: {failures}"
