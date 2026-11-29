"""Characterization Test Suite: Locks in current correct system behavior.

Step Safety-Net (Requirement 1):
1. Policy question: Verifies attendance condonation policy facts directly against
   data/provided/attendance_policy.txt (Lines 10-13).
2. Database question: Verifies student STU001 academic record facts directly against
   data/database/students.csv (Line 2).
3. Out-of-scope refusal question: Verifies immediate refusal without hallucinations
   for pure external queries (config/router_examples.yaml: Line 34).
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_characterization_policy_question():
    """Characterization test 1: Institutional Policy Question.
    
    Question: 'What are the rules for attendance condonation on medical grounds?'
    Expected Facts:
      - '65%' and '74%' (allowed attendance bracket)
      - 'inpatient medical certificate' (medical documentation requirement)
      - '5 working days' (submission timeline)
    Source Record ID: 'attendance_policy_p1_c2'
    Real Evidence File: data/provided/attendance_policy.txt (Lines 10-13)
    """
    payload = {"question": "What are the rules for attendance condonation on medical grounds?"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 200, f"Expected HTTP 200, got {response.status_code}"

    data = response.json()
    answer = data.get("answer", "")
    sources = data.get("sources", [])

    # Verify expected facts from data/provided/attendance_policy.txt:L10-L13
    assert "65%" in answer, f"Expected '65%' in answer, got: {answer}"
    assert "74%" in answer, f"Expected '74%' in answer, got: {answer}"
    assert "medical certificate" in answer.lower(), (
        f"Expected 'medical certificate' in answer, got: {answer}"
    )
    assert "5 working days" in answer.lower(), (
        f"Expected '5 working days' in answer, got: {answer}"
    )

    # Verify source citation matches actual policy chunk
    source_ids = [s.get("record_id") for s in sources]
    assert any("attendance_policy" in sid for sid in source_ids), (
        f"Expected attendance_policy chunk citation in sources, got: {source_ids}"
    )
    assert data.get("confidence", 0.0) > 0.0, "Expected non-zero confidence for policy answer"


def test_characterization_database_question():
    """Characterization test 2: Institutional Database Question.
    
    Question: 'What is the CGPA of student STU001?'
    Expected Facts:
      - '9.4' (exact student CGPA)
      - 'Aarav Sharma' (student canonical name)
      - 'Computer Science' (student department)
    Source Record ID: 'student_by_id:row_1'
    Real Evidence File: data/database/students.csv (Line 2)
    """
    payload = {"question": "What is the CGPA of student STU001?"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 200, f"Expected HTTP 200, got {response.status_code}"

    data = response.json()
    answer = data.get("answer", "")
    sources = data.get("sources", [])

    # Verify expected facts from data/database/students.csv:L2
    assert "9.4" in answer, f"Expected '9.4' in answer, got: {answer}"
    assert "Aarav Sharma" in answer, f"Expected 'Aarav Sharma' in answer, got: {answer}"
    assert "Computer Science" in answer, f"Expected 'Computer Science' in answer, got: {answer}"

    # Verify query type (from header or body) and source citation
    query_type = data.get("query_type") or response.headers.get("X-Query-Type")
    assert query_type == "DATABASE_QUERY"
    source_ids = [s.get("record_id") for s in sources]
    assert "students:STU001" in source_ids, (
        f"Expected 'students:STU001' in source citations, got: {source_ids}"
    )
    assert data.get("confidence") >= 0.95, f"Expected high confidence for DB query, got {data.get('confidence')}"


def test_characterization_refusal_question():
    """Characterization test 3: Out-of-Scope Refusal Question.
    
    Question: 'What is the capital of France?'
    Expected Behavior:
      - Polite refusal stating question is outside the scope of institutional records
      - Zero confidence (0.0)
      - Query type: 'UNSUPPORTED_QUERY'
      - Zero sources cited
      - Response header 'X-Refusal-Reason': 'out_of_scope'
      - Response header 'X-Query-Type': 'UNSUPPORTED_QUERY'
    Real Rule File: config/router_examples.yaml (Line 34)
    """
    payload = {"question": "What is the capital of France?"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 200, f"Expected HTTP 200, got {response.status_code}"

    data = response.json()
    answer = data.get("answer", "").lower()

    # Verify refusal text and metadata
    assert ("outside the scope" in answer or "could not find sufficient" in answer), f"Expected refusal text, got: {data.get('answer')}"
    assert data.get("confidence") == 0.0, f"Expected confidence 0.0 for refusal, got {data.get('confidence')}"
    ref_query_type = data.get("query_type") or response.headers.get("X-Query-Type")
    assert ref_query_type == "UNSUPPORTED_QUERY", (
        f"Expected query_type 'UNSUPPORTED_QUERY', got {ref_query_type}"
    )
    assert data.get("sources") == [], f"Expected empty sources for refusal, got {data.get('sources')}"

    # Verify response headers
    refusal_header = response.headers.get("X-Refusal-Reason")
    assert refusal_header == "out_of_scope", (
        f"Expected X-Refusal-Reason header 'out_of_scope', got: {refusal_header}"
    )


def test_characterization_working_document_question():
    """Characterization test 4: Working Institutional Document Question.
    
    Question: 'What is the minimum annual CTC threshold for Tier 1 Dream Companies in campus placement?'
    Evidence: data/provided/placement_policy.txt:L13 (Section 2: >= 12.0 LPA)
    Expected Behavior:
      - HTTP 200
      - Answer contains '12.0'
      - Sources contains 'placement_policy_p1_c2'
      - Confidence >= 0.70
      - Query type: DOCUMENT_QUERY
    """
    payload = {"question": "What is the minimum annual CTC threshold for Tier 1 Dream Companies in campus placement?"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 200, f"Expected HTTP 200, got {response.status_code}"

    data = response.json()
    answer = data.get("answer", "")
    sources = data.get("sources", [])

    assert "12.0" in answer, f"Expected '12.0' in answer, got: {answer}"
    source_ids = [s.get("record_id") for s in sources]
    assert any("placement_policy" in sid for sid in source_ids), (
        f"Expected placement_policy chunk citation in sources, got: {source_ids}"
    )
    assert data.get("confidence", 0.0) >= 0.70, (
        f"Expected confidence >= 0.70 for document query, got {data.get('confidence')}"
    )
    query_type = data.get("query_type") or response.headers.get("X-Query-Type")
    assert query_type == "DOCUMENT_QUERY", (
        f"Expected query_type 'DOCUMENT_QUERY', got {query_type}"
    )


def test_characterization_falsely_rejected_question():
    """Characterization test 5: Faculty Head of Department query must fail closed without student leakage.

    Question: 'Who is the Head of the Computer Science Department?'
    Institutional context: Faculty/HOD directory records are not present in institutional data.
    Previously this deflected into candidate ranking or student lookup; it must now cleanly
    refuse as UNSUPPORTED_QUERY / out_of_scope with confidence 0.0 and zero student leakage.
    """
    payload = {"question": "Who is the Head of the Computer Science Department?"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 200, f"Expected HTTP 200, got {response.status_code}"

    data = response.json()
    refusal_reason = response.headers.get("X-Refusal-Reason")
    query_type = data.get("query_type") or response.headers.get("X-Query-Type")
    assert query_type == "UNSUPPORTED_QUERY", f"Expected UNSUPPORTED_QUERY, got {query_type}"
    assert refusal_reason == "out_of_scope", (
        f"Expected X-Refusal-Reason header 'out_of_scope', got: {refusal_reason}"
    )
    assert data.get("confidence") == 0.0, (
        f"Expected confidence 0.0, got: {data.get('confidence')}"
    )
    ans_low = data.get("answer", "").lower()
    assert "could not find sufficient" in ans_low or "outside the scope" in ans_low
    assert "aarav" not in ans_low and "cgpa" not in ans_low


