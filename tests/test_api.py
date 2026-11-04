"""API integration tests verifying endpoints, error handling, input validation, and request tracing."""

import sqlite3
import pytest
from fastapi.testclient import TestClient

from app.api.schemas import AskRequest, AskResponse, HealthResponse, SourceCitation
from app.database.init_db import get_db_connection
from app.main import app

client = TestClient(app)


def test_api_schemas_import_and_instantiation():
    """Verifies app.api.schemas exports and contract compatibility."""
    req = AskRequest(question="What is the exam policy?", user_id="USR001")
    assert req.question == "What is the exam policy?"
    citation = SourceCitation(record_id="doc_1", snippet="quote")
    res = AskResponse(answer="Yes", sources=[citation], confidence=0.85)
    assert res.confidence == 0.85
    health = HealthResponse(status="ok")
    assert health.status == "ok"


def test_health_check_returns_ok():
    """Verifies GET /api/v1/health returns status ok."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "profile" in data
    assert "model" in data
    assert "X-Request-ID" in response.headers


def test_ask_endpoint_success():
    """Verifies POST /api/v1/ask accepts valid payload and returns grounded answer."""
    payload = {
        "question": "What is the minimum attendance requirement to write end-semester exams?",
        "user_id": "STU001",
    }
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert "answer" in data
    assert "sources" in data
    assert "confidence" in data
    assert isinstance(data["sources"], list)
    assert 0.0 <= data["confidence"] <= 1.0
    assert "X-Request-ID" in response.headers


def test_ask_endpoint_empty_question_rejected():
    """Verifies POST /api/v1/ask rejects empty question with clean 422 JSON."""
    payload = {"question": "", "user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data
    assert "X-Request-ID" in response.headers


def test_ask_endpoint_whitespace_only_question_rejected():
    """Verifies POST /api/v1/ask rejects whitespace-only questions with clean 422 JSON."""
    payload = {"question": "     \t \n   ", "user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data


def test_ask_endpoint_question_too_long_rejected():
    """Verifies POST /api/v1/ask rejects questions exceeding max character boundary."""
    payload = {"question": "A" * 1005, "user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data


def test_ask_endpoint_invalid_user_id_rejected():
    """Verifies POST /api/v1/ask rejects user_id with unsafe characters."""
    payload = {
        "question": "What is student CGPA?",
        "user_id": "admin'; DROP TABLE query_log;--",
    }
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data


def test_ask_endpoint_malformed_request_rejected():
    """Verifies POST /api/v1/ask rejects payload without required 'question' field."""
    payload = {"user_id": "STU001"}  # missing question
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data
    assert "X-Request-ID" in response.headers


def test_request_id_end_to_end_traceability():
    """Verifies that an incoming X-Request-ID is preserved in header and persists in query_log."""
    custom_trace_id = "TRACE_98765"
    test_user = "AUDIT_USER"
    test_q = "What is the CGPA of STU001?"

    response = client.post(
        "/api/v1/ask",
        json={"question": test_q, "user_id": test_user},
        headers={"X-Request-ID": custom_trace_id},
    )
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID") == custom_trace_id

    conn = get_db_connection()
    try:
        cur = conn.execute(
            """
            SELECT request_id, user_id, question, query_type 
            FROM query_log 
            WHERE request_id = ?;
            """,
            (custom_trace_id,),
        )
        row = cur.fetchone()
        assert row is not None
        assert row["request_id"] == custom_trace_id
        assert row["user_id"] == test_user
        assert row["question"] == test_q
    finally:
        conn.close()


def test_feedback_endpoint_success():
    """Verifies POST /api/v1/feedback records thumbs up/down and returns 201."""
    payload = {
        "question": "What is the CGPA of STU001?",
        "answer": "The CGPA of student STU001 is 8.85.",
        "rating": 1,
        "user_id": "student_aarav",
        "comment": "Accurate and fast citation.",
    }
    response = client.post("/api/v1/feedback", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "recorded"
    assert data["id"] is not None

    conn = get_db_connection()
    try:
        cur = conn.execute("SELECT * FROM feedback WHERE id = ?;", (data["id"],))
        row = cur.fetchone()
        assert row is not None
        assert row["rating"] == 1
        assert row["user_id"] == "student_aarav"
        assert row["comment"] == "Accurate and fast citation."
    finally:
        conn.close()


def test_feedback_endpoint_invalid_rating():
    """Verifies POST /api/v1/feedback rejects ratings other than 1 and -1."""
    payload = {
        "question": "What is the CGPA of STU001?",
        "answer": "8.85",
        "rating": 5,
    }
    response = client.post("/api/v1/feedback", json=payload)
    assert response.status_code == 422


# =============================================================================
# API Contract Regression Tests (Requirements 1-9)
# =============================================================================

def test_ask_endpoint_strict_response_fields():
    """Requirement 2: Response contains strictly {answer, sources, confidence} and no unintended fields."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"answer", "sources", "confidence"}, (
        f"Unexpected fields in /ask response: {set(data.keys()) - {'answer', 'sources', 'confidence'}}"
    )
    assert isinstance(data["answer"], str)
    assert isinstance(data["sources"], list)
    assert isinstance(data["confidence"], (int, float))


def test_ask_endpoint_optional_user_id_omitted():
    """Requirement 3: user_id is optional; query succeeds when user_id is omitted."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert response.status_code == 200
    data = response.json()
    assert len(data["answer"]) > 0
    assert len(data["sources"]) >= 1
    assert data["confidence"] > 0.0


def test_ask_endpoint_optional_user_id_whitespace_normalized():
    """Requirement 3: user_id with only whitespace is safely treated as None (not an error)."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?", "user_id": "   "})
    assert response.status_code == 200
    data = response.json()
    assert len(data["answer"]) > 0


def test_ask_endpoint_sources_schema_and_evidence():
    """Requirement 5: Every source in sources list has valid record_id and snippet <= 300 chars."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert response.status_code == 200
    data = response.json()
    assert len(data["sources"]) >= 1
    for src in data["sources"]:
        assert set(src.keys()) == {"record_id", "snippet"}
        assert isinstance(src["record_id"], str) and len(src["record_id"]) > 0
        assert isinstance(src["snippet"], str) and 0 < len(src["snippet"]) <= 300


def test_ask_endpoint_confidence_is_calculated():
    """Requirement 6: Confidence is calculated and rounded to 2 decimals, zero on refusal."""
    # 1. Valid question -> non-zero confidence
    resp_valid = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    data_valid = resp_valid.json()
    assert 0.0 < data_valid["confidence"] <= 1.0
    assert round(data_valid["confidence"], 2) == data_valid["confidence"]

    # 2. Refusal question -> exactly 0.0 confidence and empty sources
    resp_refuse = client.post("/api/v1/ask", json={"question": "What is the capital of Australia?"})
    data_refuse = resp_refuse.json()
    assert data_refuse["confidence"] == 0.0
    assert data_refuse["sources"] == []


def test_health_endpoint_fast_and_zero_expensive_operations():
    """Requirement 7: Health endpoint returns status ok without expensive operations."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    # Ensure deep checks were not triggered on default health check
    assert data.get("checks") is None


def test_ask_endpoint_document_question_contract():
    """Verifies document regulation questions match contract."""
    response = client.post("/api/v1/ask", json={
        "question": "What is the minimum attendance requirement to write end-semester examinations?",
        "user_id": "STU001",
    })
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert isinstance(data["answer"], str) and len(data["answer"]) > 0
    assert isinstance(data["sources"], list) and len(data["sources"]) > 0
    for src in data["sources"]:
        assert set(src.keys()) == {"record_id", "snippet"}
        assert len(src["record_id"]) > 0
        assert 0 < len(src["snippet"]) <= 300
    assert 0.0 < data["confidence"] <= 1.0


def test_ask_endpoint_placement_question_contract():
    """Verifies placement eligibility questions match contract."""
    response = client.post("/api/v1/ask", json={
        "question": "Is student STU001 eligible for campus placement drives according to policy?",
        "user_id": "STU001",
    })
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert isinstance(data["answer"], str) and len(data["answer"]) > 0
    assert isinstance(data["sources"], list) and len(data["sources"]) > 0
    for src in data["sources"]:
        assert set(src.keys()) == {"record_id", "snippet"}
        assert len(src["record_id"]) > 0
        assert 0 < len(src["snippet"]) <= 300
    assert 0.0 < data["confidence"] <= 1.0


def test_ask_endpoint_ambiguous_question_contract():
    """Verifies ambiguous questions return clean refusal/clarification with contract shape."""
    response = client.post("/api/v1/ask", json={
        "question": "What are the rules?",
        "user_id": "STU001",
    })
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert isinstance(data["answer"], str) and len(data["answer"]) > 0
    assert data["sources"] == []
    assert data["confidence"] == 0.0



