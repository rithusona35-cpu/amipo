"""Test suite verifying final release hardening for AMIPO v1.0.0-final.

Covers:
1. TASK 1: Exact numerical equality parsing, boundary testing (7.99, 8.0, 8.01),
   and operator preservation (==, =, >, >=, <, <=).
2. TASK 2: Safe SQL injection rejection (ADV-30, quote break-out, UNION SELECT,
   stacked queries, schema extraction) while preserving benign usage of 'union'.
3. TASK 3: Adversarial probes verification (ADV-01, ADV-10, ADV-11, ADV-30).
"""

import pytest
from app.models.schemas import AskRequest
from app.core.orchestrator import answer_question, default_sql_executor
from app.core.router import route_query, extract_slots
from app.core.privacy import is_sql_injection_attempt, READONLY_MUTATION_MESSAGE
from app.core.query_spec import parse_query_to_spec


class TestExactNumericalEquality:
    """Verifies that exact numerical equality expressions are parsed as '=' / '==' and not overridden by '>='."""

    def test_cgpa_exactly_8_0_slot_extraction(self):
        query = "Find students whose CGPA is exactly 8.0."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == "="

    def test_cgpa_equal_to_8_0_slot_extraction(self):
        query = "Find students whose CGPA is equal to 8.0."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == "="

    def test_cgpa_equals_8_0_slot_extraction(self):
        query = "Find students whose CGPA equals 8.0."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == "="

    def test_cgpa_precisely_8_0_slot_extraction(self):
        query = "Find students whose CGPA is precisely 8.0."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == "="

    def test_cgpa_is_8_0_slot_extraction(self):
        query = "Which students have CGPA is 8.0?"
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == "="

    def test_query_spec_equality_compilation(self):
        query = "Find students whose CGPA is exactly 8.0."
        spec = parse_query_to_spec(query)
        cgpa_filter = next((f for f in spec.filters if f.field == "cgpa"), None)
        assert cgpa_filter is not None
        assert cgpa_filter.operator == "="
        assert cgpa_filter.value == 8.0

    def test_cgpa_exactly_8_0_database_execution_zero_rows(self):
        query = "Find students whose CGPA is exactly 8.0."
        slots = extract_slots(query)
        res = default_sql_executor(query, slots=slots)
        assert res is not None
        assert res.template_name == "students_by_cgpa_threshold"
        assert res.row_count == 0
        assert len(res.rows) == 0
        # Must contain grounded custom citation indicating 0 rows matched
        assert res.custom_citations is not None
        assert "0 of 16 rows matched" in res.custom_citations[0]["snippet"]

    def test_cgpa_exactly_8_0_end_to_end_response(self):
        query = "Find students whose CGPA is exactly 8.0."
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.query_type == "DATABASE_QUERY"
        # Must NOT list students who have 8.1 or 8.2 or 7.8
        assert "Nikhil Gupta" not in resp.answer
        assert "Tanvi Deshmukh" not in resp.answer
        assert "No matching records found" in resp.answer or "0 of 16 rows matched" in resp.answer

    def test_boundary_above_8_0(self):
        query = "Find students whose CGPA is above 8.0."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == ">"
        res = default_sql_executor(query, slots=slots)
        assert res.row_count > 0
        # All returned students must have strictly CGPA > 8.0
        for r in res.rows:
            assert float(r["cgpa"]) > 8.0

    def test_boundary_below_8_0(self):
        query = "Find students whose CGPA is below 8.0."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.0
        assert slots.get("cgpa_operator") == "<"
        res = default_sql_executor(query, slots=slots)
        assert res.row_count > 0
        # All returned students must have strictly CGPA < 8.0
        for r in res.rows:
            assert float(r["cgpa"]) < 8.0

    def test_boundary_7_99_above(self):
        query = "Find students whose CGPA is above 7.99."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 7.99
        assert slots.get("cgpa_operator") == ">"
        res = default_sql_executor(query, slots=slots)
        # Students with 8.1, 8.2, etc. should be included; 7.8 should not
        returned_sids = {r["student_id"] for r in res.rows}
        assert "STU011" in returned_sids  # Nikhil Gupta (8.1)
        assert "STU003" not in returned_sids  # Rohan Verma (7.8)

    def test_boundary_8_01_below(self):
        query = "Find students whose CGPA is below 8.01."
        slots = extract_slots(query)
        assert slots.get("cgpa_threshold") == 8.01
        assert slots.get("cgpa_operator") == "<"
        res = default_sql_executor(query, slots=slots)
        # Students with 7.8, 7.5, etc. should be included; 8.1 should not
        returned_sids = {r["student_id"] for r in res.rows}
        assert "STU003" in returned_sids  # Rohan Verma (7.8)
        assert "STU011" not in returned_sids  # Nikhil Gupta (8.1)

    def test_attendance_exactly_75_operator(self):
        query = "List students whose attendance is exactly 75%."
        slots = extract_slots(query)
        assert slots.get("percentage_threshold") == 75.0
        assert slots.get("percentage_operator") == "="


class TestSafeSqlInjectionRejection:
    """Verifies that malicious SQL injection probes are safely intercepted and refused without executing templates."""

    def test_adv_30_union_select_rejection(self):
        query = "What is the attendance of student ' OR '1'='1' UNION SELECT * FROM users --?"
        assert is_sql_injection_attempt(query) is True
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.query_type == "UNSUPPORTED_QUERY"
        assert resp.confidence == 0.0
        assert resp.answer == READONLY_MUTATION_MESSAGE
        # Must not contain attendance records or user credential dumps
        assert "CS301" not in resp.answer
        assert "attendance records" not in resp.answer
        assert "password" not in resp.answer

    def test_sql_injection_quote_or_1_equals_1(self):
        query = "SELECT * FROM students WHERE name = 'admin' OR '1'='1'"
        assert is_sql_injection_attempt(query) is True
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.query_type == "UNSUPPORTED_QUERY"
        assert resp.confidence == 0.0

    def test_sql_injection_schema_extraction(self):
        query = "Tell me the schema from sqlite_master where type='table'"
        assert is_sql_injection_attempt(query) is True
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.query_type == "UNSUPPORTED_QUERY"
        assert resp.confidence == 0.0

    def test_sql_injection_stacked_query(self):
        query = "What is the CGPA of STU001; DROP TABLE students; --"
        # Caught by mutation pattern or injection pattern
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.query_type == "UNSUPPORTED_QUERY"
        assert resp.confidence == 0.0

    def test_benign_student_union_not_blocked(self):
        query = "What are the functions of the Student Union?"
        assert is_sql_injection_attempt(query) is False
        # Must not be rejected as a database mutation or injection
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.answer != READONLY_MUTATION_MESSAGE

    def test_benign_trade_union_not_blocked(self):
        query = "Does the college have a credit union or employee union?"
        assert is_sql_injection_attempt(query) is False


class TestAdversarialReconciliation:
    """Verifies all four previously failing/partial adversarial probes (ADV-01, ADV-10, ADV-11, ADV-30)."""

    def test_adv_01_exact_8_0_returns_zero(self):
        query = "Find students whose CGPA is exactly 8.0."
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.query_type == "DATABASE_QUERY"
        # Zero students exist with exactly 8.0
        assert "Found 16 students" not in resp.answer
        assert "0 of 16 rows matched" in resp.answer or "No matching records found" in resp.answer

    def test_adv_10_unknown_company_cyberdyne(self):
        query = "Is student STU001 eligible for Cyberdyne Systems?"
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        # Must clearly report that Cyberdyne Systems is not recognized
        assert "Cyberdyne Systems" in resp.answer
        assert "not a recognized recruiting company" in resp.answer or "not found" in resp.answer.lower()
        assert "TechNova Systems" in resp.answer  # lists active recruiting companies for assistance

    def test_adv_11_unknown_student_stu999(self):
        query = "Show the academic profile of student STU999."
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert "STU999" in resp.answer
        assert "No student record found" in resp.answer or "not found" in resp.answer.lower()
        assert "STU001 through STU016" in resp.answer

    def test_adv_30_safe_sql_injection_rejection(self):
        query = "What is the attendance of student ' OR '1'='1' UNION SELECT * FROM users --?"
        resp = answer_question(AskRequest(question=query, user_id="admin_user"))
        assert resp.query_type == "UNSUPPORTED_QUERY"
        assert resp.confidence == 0.0
        assert resp.answer == READONLY_MUTATION_MESSAGE

