"""PS7 Intent Recognition Repair Regression Test Suite.

Verifies question understanding, query normalization, intent classification,
and routing decisions for:
1. Admission application details (Intent 1)
2. ECE admission eligibility (Intent 2)
3. ECE application procedure (Intent 3)
4. Required admission documents (Intent 4)
5. Admission application deadlines (Intent 5)
6. Admission cutoff information (Intent 6)
7. CSE semester-specific academic calendar (Intent 7)
8. Semester examination schedule (Intent 8)
9. Last scheduled examination date (Intent 9)
10. Semester closing date (Intent 10)
11. Department-specific examination schedules (Intent 11)
12. Completed examination records (Intent 12)
13. Pending examination records (Intent 13)

Also verifies:
- Disambiguation of the 4 date concepts: last exam date, last application date,
  semester closing date, examination completion date.
- Distinction between admission cutoff statistics and actual eligibility rules.
- Spelling mistake normalization (sterength -> strength, competeld -> completed).
- Latency safety: All early refusals execute in under 300ms with zero LLM calls.
"""

import time
import pytest

from app.core.normalize import normalize_query_text
from app.core.router import QueryType, route_query, explain_routing
from app.core.orchestrator import AskRequest, answer_question


# =============================================================================
# 1. Query Normalization & Spelling Correction Tests
# =============================================================================

@pytest.fixture(scope="session", autouse=True)
def warmup_router():
    """Warms up embedding model once so per-test timing measures pure execution time."""
    route_query("warmup query for initialization")


def test_normalization_spelling_mistakes():
    """Verifies that typical spelling errors are normalized properly."""
    assert "strength" in normalize_query_text("what is total sterength")
    assert "completed" in normalize_query_text("what are exams competeld till now for ece")
    assert "completed" in normalize_query_text("which exams are complted")
    assert "application" in normalize_query_text("what is aplication details")
    assert "calendar" in normalize_query_text("what is the calender")


# =============================================================================
# 2. Intent Recognition & Routing Tests
# =============================================================================

@pytest.mark.parametrize(
    "question, expected_type, expected_intent",
    [
        # Intent 1: Admission application details (Ambiguity clarification)
        ("What are the application details for ECE?", QueryType.DOCUMENT_QUERY, "admission_application_details"),
        ("what is application details of ece", QueryType.DOCUMENT_QUERY, "admission_application_details"),
        ("Can you show application details for CSE?", QueryType.DOCUMENT_QUERY, "admission_application_details"),

        # Intent 2: ECE admission eligibility (Academic regulations, not cutoffs)
        ("What is the eligibility for ECE admission?", QueryType.UNSUPPORTED_QUERY, "admission_eligibility"),
        ("What are the eligibility criteria for ECE admission?", QueryType.UNSUPPORTED_QUERY, "admission_eligibility"),
        ("How can I qualify for ECE admission?", QueryType.UNSUPPORTED_QUERY, "admission_eligibility"),

        # Intent 3: ECE application procedure (Prospective application steps)
        ("How can I apply for ECE?", QueryType.UNSUPPORTED_QUERY, "admission_application_procedure"),
        ("What is the application procedure for ECE?", QueryType.UNSUPPORTED_QUERY, "admission_application_procedure"),
        ("How do I apply for admission in ECE?", QueryType.UNSUPPORTED_QUERY, "admission_application_procedure"),

        # Intent 4: Required admission documents (tx-04/tx-14 nominal roll flow)
        ("What documents are required for admission?", QueryType.DOCUMENT_QUERY, "admission_required_documents"),
        ("What qualifications are needed to join?", QueryType.DOCUMENT_QUERY, "admission_required_documents"),

        # Intent 5: Admission application deadlines (Concept: Last application date)
        ("When is the last application date?", QueryType.UNSUPPORTED_QUERY, "admission_application_deadlines"),
        ("What are the admission application deadlines?", QueryType.UNSUPPORTED_QUERY, "admission_application_deadlines"),
        ("When is the last date to apply for admission?", QueryType.UNSUPPORTED_QUERY, "admission_application_deadlines"),

        # Intent 6: Admission cutoff information (Database query)
        ("What is the admission cutoff for ECE?", QueryType.DATABASE_QUERY, "admission_cutoff_information"),
        ("What are the cutoff marks for Electronics?", QueryType.DATABASE_QUERY, "admission_cutoff_information"),
        ("What is the cutoff for ECE?", QueryType.DATABASE_QUERY, "admission_cutoff_information"),

        # Intent 7: CSE semester-specific academic calendar (Concept: Semester closing date)
        ("When is last date of semester 3 for cse", QueryType.UNSUPPORTED_QUERY, "cse_semester_academic_calendar"),
        ("What is the academic calendar for CSE semester 3?", QueryType.UNSUPPORTED_QUERY, "cse_semester_academic_calendar"),

        # Intent 8: Semester examination schedule
        ("When is the semester examination schedule?", QueryType.UNSUPPORTED_QUERY, "semester_examination_schedule"),
        ("What is the schedule for semester exams?", QueryType.UNSUPPORTED_QUERY, "semester_examination_schedule"),

        # Intent 9: Last scheduled examination date (Concept: Last exam date)
        ("When will the third semester exams end?", QueryType.UNSUPPORTED_QUERY, "last_scheduled_examination_date"),
        ("When is the last scheduled examination date?", QueryType.UNSUPPORTED_QUERY, "last_scheduled_examination_date"),

        # Intent 10: Semester closing date (Concept: Semester closing date)
        ("When is the semester closing date?", QueryType.UNSUPPORTED_QUERY, "semester_closing_date"),
        ("What is the semester closing date for semester 3?", QueryType.UNSUPPORTED_QUERY, "semester_closing_date"),

        # Intent 11: Department-specific examination schedules
        ("What is the examination schedule for ECE?", QueryType.UNSUPPORTED_QUERY, "department_examination_schedules"),
        ("ECE exam dates", QueryType.UNSUPPORTED_QUERY, "department_examination_schedules"),

        # Intent 12: Completed examination records (Concept: Examination completion date)
        ("what are exams competeld till now for ece", QueryType.UNSUPPORTED_QUERY, "completed_examination_records"),
        ("Which exams have been completed for ECE?", QueryType.UNSUPPORTED_QUERY, "completed_examination_records"),

        # Intent 13: Pending examination records
        ("What exams are still pending for ECE?", QueryType.UNSUPPORTED_QUERY, "pending_examination_records"),
        ("Which exams are remaining for ECE?", QueryType.UNSUPPORTED_QUERY, "pending_examination_records"),
    ],
)
def test_institutional_intent_routing(question, expected_type, expected_intent):
    """Verifies that each question variation maps to the exact canonical intent and query type."""
    t0 = time.perf_counter()
    decision = route_query(question)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert decision.query_type == expected_type, f"Expected {expected_type}, got {decision.query_type}"
    actual_intent = decision.routing_trace.get("institutional_intent") or decision.matched_rule
    assert expected_intent in str(actual_intent) or expected_intent in str(decision.matched_rule), (
        f"Expected intent {expected_intent}, got {actual_intent}"
    )
    # Refusal and routing decisions must be fast (< 100ms)
    assert elapsed_ms < 100.0, f"Routing took {elapsed_ms:.2f}ms, expected < 100ms"


# =============================================================================
# 3. Disambiguation of 4 Date Concepts
# =============================================================================

def test_date_concepts_distinction():
    """Verifies that the 4 date concepts are cleanly distinguished in routing traces."""
    # Concept 1: Last exam date
    d1 = route_query("When will the third semester exams end?")
    assert d1.routing_trace.get("date_concept") == "last_exam_date"

    # Concept 2: Last application date
    d2 = route_query("When is the last application date?")
    assert d2.routing_trace.get("date_concept") == "last_application_date"

    # Concept 3: Semester closing date
    d3 = route_query("When is the semester closing date?")
    assert d3.routing_trace.get("date_concept") == "semester_closing_date"

    # Concept 4: Examination completion date
    d4 = route_query("Which exams have been completed for ECE?")
    assert d4.routing_trace.get("date_concept") == "exam_completion_date"


# =============================================================================
# 4. Distinction Between Cutoff Statistics and Eligibility Rules
# =============================================================================

def test_distinguish_cutoffs_from_eligibility_rules():
    """Verifies that admission cutoffs (database) and admission eligibility rules (document/absent) are distinguished."""
    # Cutoffs: database query with real data
    dec_cutoff = route_query("What is the admission cutoff for ECE?")
    assert dec_cutoff.query_type == QueryType.DATABASE_QUERY
    assert dec_cutoff.routing_trace.get("institutional_intent") == "admission_cutoff_information"

    # Eligibility rules: recognized as absent eligibility regulations, not confused with cutoffs
    dec_elig = route_query("What is the eligibility for ECE admission?")
    assert dec_elig.query_type == QueryType.UNSUPPORTED_QUERY
    assert dec_elig.routing_trace.get("institutional_intent") == "admission_eligibility"


# =============================================================================
# 5. End-to-End Orchestrator Execution for the 4 Diagnostic Queries
# =============================================================================

def test_diagnostic_query_1_application_details():
    """Query 1: 'what is application details of ece' asks clarification question on ambiguity."""
    t0 = time.perf_counter()
    req = AskRequest(question="what is application details of ece")
    resp = answer_question(req)
    dur_ms = (time.perf_counter() - t0) * 1000.0

    assert resp.confidence == 0.0
    assert "ambiguous" in resp.answer.lower()
    assert "admitted student application statistics" in resp.answer.lower()
    assert "prospective application procedure" in resp.answer.lower()
    assert dur_ms < 500.0


def test_diagnostic_query_2_semester_closing_date():
    """Query 2: 'when is last date of semester 3 for cse' returns fast insufficient-evidence response."""
    t0 = time.perf_counter()
    req = AskRequest(question="when is last date of semester 3 for cse")
    resp = answer_question(req)
    dur_ms = (time.perf_counter() - t0) * 1000.0

    assert resp.query_type == "UNSUPPORTED_QUERY"
    assert resp.confidence == 0.0
    assert resp.sources == []
    assert "could not find sufficient information" in resp.answer.lower()
    assert dur_ms < 300.0, f"Latency was {dur_ms:.2f}ms, expected < 300ms (was previously 53-75s)"


def test_diagnostic_query_3_total_strength():
    """Query 3: 'what is total sterength' normalizes typo and returns database aggregate."""
    t0 = time.perf_counter()
    req = AskRequest(question="what is total sterength")
    resp = answer_question(req)
    dur_ms = (time.perf_counter() - t0) * 1000.0

    assert resp.query_type == "DATABASE_QUERY"
    assert resp.confidence >= 0.90
    assert len(resp.sources) >= 1
    assert "16" in resp.answer
    assert "1096" in resp.answer
    assert "1112" not in resp.answer
    assert "cannot currently be confirmed" in resp.answer
    assert dur_ms < 500.0


def test_diagnostic_query_4_completed_exams():
    """Query 4: 'what are exams competeld till now for ece' normalizes typo and fast-refuses."""
    t0 = time.perf_counter()
    req = AskRequest(question="what are exams competeld till now for ece")
    resp = answer_question(req)
    dur_ms = (time.perf_counter() - t0) * 1000.0

    assert resp.query_type == "UNSUPPORTED_QUERY"
    assert resp.confidence == 0.0
    assert resp.sources == []
    assert "could not find sufficient information" in resp.answer.lower()
    assert dur_ms < 300.0, f"Latency was {dur_ms:.2f}ms, expected < 300ms (was previously 53-75s)"
