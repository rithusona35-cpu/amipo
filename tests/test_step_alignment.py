"""Test suite for STEP ALIGN: Never answer a different question than the one asked.

Covers:
1. Transcript regression cases (tx-01 to tx-21) from evaluation/transcript_regression_cases.json
2. 25 general paraphrases and typos
3. Department query safety: asserts that no student rows/names are returned for department questions
4. Property test: executed template/engine entity strictly matches question entity
"""

import json
from pathlib import Path
import re
import pytest

from app.core.orchestrator import answer_question
from app.core.query_spec import extract_question_entity, parse_query_to_spec
from app.core.router import QueryType, route_query
from app.models.schemas import AskRequest


@pytest.fixture(scope="module")
def regression_cases():
    data_path = Path("evaluation/transcript_regression_cases.json")
    assert data_path.exists(), "evaluation/transcript_regression_cases.json does not exist"
    with open(data_path, "r", encoding="utf-8") as f:
        return json.load(f)["cases"]


def test_transcript_regression_cases(regression_cases):
    """Executes all 21 transcript regression cases against answer_question."""
    for case in regression_cases:
        cid = case["id"]
        q = case["question"]
        uid = case.get("user_id")

        req = AskRequest(question=q, user_id=uid)
        resp = answer_question(req)

        # 1. Faculty queries MUST refuse with fixed refusal sentence
        if case.get("should_refuse"):
            assert resp.query_type == "UNSUPPORTED_QUERY", f"[{cid}] Expected UNSUPPORTED_QUERY, got {resp.query_type}"
            assert resp.confidence == 0.0, f"[{cid}] Expected 0.0 confidence for refusal"
            assert "I could not find sufficient information in the available institutional data." in resp.answer, f"[{cid}] Missing fixed refusal sentence"
            assert len(resp.sources) == 0, f"[{cid}] Refusal must not contain sources"

        # 2. Total student questions must disclose 16 seniors & 1096 first-year admissions separately without asserting unconfirmed 1112 sum
        if case.get("expected_count"):
            if case["expected_count"] == 1112:
                assert "16" in resp.answer and "1096" in resp.answer, f"[{cid}] Expected verified counts 16 and 1096 in answer: {resp.answer}"
                assert "cannot currently be confirmed" in resp.answer.lower(), f"[{cid}] Missing incomplete-cohort notice in answer: {resp.answer}"
            else:
                assert str(case["expected_count"]) in resp.answer, f"[{cid}] Expected count {case['expected_count']} in answer: {resp.answer}"

        # 3. Department queries MUST NEVER contain individual student records/names
        if "student" in case.get("forbid_entities", []):
            lower_ans = resp.answer.lower()
            for forbidden in ["aarav", "priya", "rohan", "stu001", "stu002", "stu003"]:
                assert forbidden not in lower_ans, f"[{cid}] Forbidden student '{forbidden}' found in department answer: {resp.answer}"
            for src in resp.sources:
                assert not src.record_id.startswith("student_by_id"), f"[{cid}] Student profile template cited for department query: {src.record_id}"

        # 4. Admission requirements queries must offer nominal roll statistics across programs
        if case.get("offers_nominal_roll"):
            assert "No formal admission requirements" in resp.answer, f"[{cid}] Missing admission policy absence notice"
            assert "first-year nominal roll" in resp.answer.lower() or "admission statistics" in resp.answer.lower()
            assert len(resp.sources) > 0, f"[{cid}] Missing sources for nominal roll statistics"

        # 5. Expected substring check
        if case.get("expected_substring"):
            if case["expected_substring"].lower() not in resp.answer.lower():
                print(f"\nDEBUG [{cid}] Q: {q} | Ans: {resp.answer} | Cites: {[s.record_id for s in resp.sources]}")
            assert case["expected_substring"].lower() in resp.answer.lower(), f"[{cid}] Missing expected substring '{case['expected_substring']}'"


def test_no_student_rows_for_departments():
    """Asserts that questions asking about departments NEVER return student rows or names."""
    dept_questions = [
        "How many departments are available?",
        "What are the names of all departments",
        "List all departments",
        "Which departments are offered by the college?",
        "What departments exist here?",
    ]
    student_identifiers = [
        "Aarav Sharma", "Priya Patel", "Rohan Verma", "Sneha Rao",
        "STU001", "STU002", "STU003", "STU004", "v_students:row_",
    ]

    for q in dept_questions:
        resp = answer_question(AskRequest(question=q))
        assert resp.query_type == "DATABASE_QUERY", f"Expected DATABASE_QUERY for '{q}', got {resp.query_type}"
        for s_id in student_identifiers:
            assert s_id.lower() not in resp.answer.lower(), f"Department query '{q}' leaked student identifier '{s_id}'"
        for cite in resp.sources:
            assert not cite.record_id.startswith("student_by_id"), f"Department query cited student template: {cite.record_id}"


def test_instruction_clauses_not_split():
    """Verifies that instruction clauses are treated as formatting requests and not split into sub-queries."""
    from app.core.query_spec import split_multi_intent_query

    queries_with_instructions = [
        "What are the admission requirements? Include the source document.",
        "What is the attendance policy? Show the source.",
        "List the names of all departments? List them.",
        "What are the hostel curfew timings? Please provide citations.",
        "What is the fee for re-evaluation? Format as a list.",
    ]

    for q in queries_with_instructions:
        parts = split_multi_intent_query(q)
        assert len(parts) == 1, f"Query '{q}' was incorrectly split into {len(parts)} parts: {parts}"


def test_25_general_paraphrases_and_typos():
    """Tests 25 general paraphrases, typos, and conversational variations."""
    cases = [
        ("wht qualifications are need to join", "DOCUMENT_QUERY"),
        ("how mny depts available", "DATABASE_QUERY"),
        ("faculty count in college", "UNSUPPORTED_QUERY"),
        ("how many profs work here", "UNSUPPORTED_QUERY"),
        ("total strength of students", "DATABASE_QUERY"),
        ("overall headcount of students", "DATABASE_QUERY"),
        ("total students count", "DATABASE_QUERY"),
        ("admission reqs", "DOCUMENT_QUERY"),
        ("documents needed for joining", "DOCUMENT_QUERY"),
        ("list all department names", "DATABASE_QUERY"),
        ("which departments exist", "DATABASE_QUERY"),
        ("what courses are taught here", "DATABASE_QUERY"),
        ("course count in timetable", "DATABASE_QUERY"),
        ("how many days is college open", "DOCUMENT_QUERY"),
        ("operating days in semester", "DOCUMENT_QUERY"),
        ("rules for ia marks", "DOCUMENT_QUERY"),
        ("internal assessment regulations", "DOCUMENT_QUERY"),
        ("attendance policy criteria", "DOCUMENT_QUERY"),
        ("min attendance to write exams", "DOCUMENT_QUERY"),
        ("highest enrollment department", "DATABASE_QUERY"),
        ("department with most students", "DATABASE_QUERY"),
        ("admitted branches in first year", "DATABASE_QUERY"),
        ("faculty members total", "UNSUPPORTED_QUERY"),
        ("how many teachers are employed", "UNSUPPORTED_QUERY"),
        ("what are admission requirements? show sources", "DOCUMENT_QUERY"),
    ]

    for q, expected_type in cases:
        decision = route_query(q)
        assert decision.query_type.value == expected_type, f"Query '{q}' routed to {decision.query_type.value}, expected {expected_type}"


def test_property_template_entity_matches_question_entity():
    """Property test asserting that executed entity strictly matches question entity."""
    test_queries = [
        ("What is the total number of faculty members?", "faculty"),
        ("What is the faculty strength across departments?", "faculty"),
        ("How many faculty are working in Computer Science?", "faculty"),
        ("How many departments are available?", "department"),
        ("What are the names of all departments", "department"),
        ("List all departments", "department"),
        ("What is the total number of students?", "student"),
        ("How many students are studying here altogether?", "student"),
        ("What is the total student strength", "student"),
        ("List all courses offered", "course"),
        ("How many courses are taught?", "course"),
    ]

    for q, expected_entity in test_queries:
        extracted_entity, _ = extract_question_entity(q)
        assert extracted_entity == expected_entity, f"For '{q}': extracted '{extracted_entity}', expected '{expected_entity}'"

        spec = parse_query_to_spec(q)
        if expected_entity in ("department", "course", "faculty", "student"):
            assert spec.entity == expected_entity, f"Spec entity '{spec.entity}' did not match expected entity '{expected_entity}'"
