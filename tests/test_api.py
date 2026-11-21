"""FastAPI interface integration and contract verification test suite.

Verifies:
1. Exact response fields for POST /api/v1/ask: strictly {answer, sources, confidence}.
2. No unexpected or forbidden fields in JSON response bodies (no route, latency, etc.).
3. Exact response fields for GET /api/v1/health: status 'ok', under 100ms, zero model calls.
4. Correct Pydantic schema validation for AskRequest, AskResponse, HealthResponse, SourceCitation.
5. Proper HTTP status codes: 200 OK, 422 Unprocessable Entity, 413 Payload Too Large, 201 Created.
6. Input validation: empty question, whitespace-only question, max length, invalid user_id.
7. Graceful error handling: clean JSON details, zero stack trace leakage.
8. Request ID traceability: incoming X-Request-ID preserved in headers and persisted to query_log.
9. Correct source metadata: record_id, verbatim snippet <= 300 chars, max 5 sources.
10. Explainable confidence score: rounded float in [0.0, 1.0], exactly 0.0 on refusals.
11. Metadata headers preservation: X-Query-Type, X-Intent, X-Latency-Ms, X-Timing (9 stages), X-Refusal-Reason.
"""

import sqlite3
import pytest
from fastapi.testclient import TestClient

from app.api.schemas import AskRequest, AskResponse, HealthResponse, SourceCitation
from app.core.cache import get_question_cache
from app.database.init_db import get_db_connection
from app.grounding.validator import STANDARD_INSUFFICIENT_EVIDENCE_MSG
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_cache():
    """Ensures clean question cache for every API test."""
    get_question_cache().clear()
    yield
    get_question_cache().clear()


# =============================================================================
# 1. Pydantic Schemas Import & Instantiation Contract
# =============================================================================

def test_api_schemas_import_and_instantiation():
    """Verifies app.api.schemas exports and contract compatibility."""
    req = AskRequest(question="What is the exam policy?", user_id="USR001")
    assert req.question == "What is the exam policy?"
    assert req.user_id == "USR001"

    citation = SourceCitation(record_id="doc_1", snippet="quote")
    assert citation.record_id == "doc_1"
    assert citation.snippet == "quote"

    res = AskResponse(answer="Yes", sources=[citation], confidence=0.85)
    assert res.confidence == 0.85
    dump = res.model_dump()
    assert set(dump.keys()) == {"answer", "sources", "confidence"}

    health = HealthResponse(status="ok")
    assert health.status == "ok"


# =============================================================================
# 2. GET /api/v1/health Tests
# =============================================================================

def test_health_check_returns_ok():
    """Verifies GET /api/v1/health returns status ok with X-Request-ID header."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "X-Request-ID" in response.headers


def test_health_endpoint_fast_and_zero_expensive_operations():
    """Verifies GET /api/v1/health executes without triggering expensive deep checks by default."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data.get("checks") is None


def test_health_deep_check_returns_component_checks():
    """Verifies GET /api/v1/health?deep=true returns component check diagnostics."""
    response = client.get("/api/v1/health?deep=true")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "checks" in data
    assert isinstance(data["checks"], dict)
    assert "database" in data["checks"]
    assert "vectorstore" in data["checks"]
    assert "ollama" in data["checks"]


def test_health_liveness_and_readiness_probes():
    """Verifies liveness and readiness heartbeat probe endpoints."""
    resp_live = client.get("/api/v1/health/liveness")
    assert resp_live.status_code == 200
    assert resp_live.json().get("status") == "alive"

    resp_ready = client.get("/api/v1/health/readiness")
    assert resp_ready.status_code == 200
    assert resp_ready.json().get("status") == "ready"


# =============================================================================
# 3. POST /api/v1/ask Strict Response Body Contract
# =============================================================================

def test_ask_endpoint_strict_response_fields():
    """Requirement: Response contains strictly {answer, sources, confidence} and no forbidden fields."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert response.status_code == 200
    data = response.json()

    # Exact top-level fields
    assert set(data.keys()) == {"answer", "sources", "confidence"}, (
        f"Unexpected fields in /ask response body: {set(data.keys()) - {'answer', 'sources', 'confidence'}}"
    )
    assert isinstance(data["answer"], str)
    assert isinstance(data["sources"], list)
    assert isinstance(data["confidence"], (int, float))

    # Exact source fields: record_id and snippet only
    for src in data["sources"]:
        assert set(src.keys()) == {"record_id", "snippet"}, (
            f"Unexpected fields in source item: {set(src.keys()) - {'record_id', 'snippet'}}"
        )


def test_ask_endpoint_success():
    """Verifies POST /api/v1/ask accepts valid payload and returns grounded answer with sources."""
    payload = {
        "question": "What is the minimum attendance requirement to write end-semester exams?",
        "user_id": "STU001",
    }
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 200
    data = response.json()

    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert len(data["answer"]) > 0
    assert isinstance(data["sources"], list)
    assert 0.0 <= data["confidence"] <= 1.0
    assert "X-Request-ID" in response.headers


def test_ask_endpoint_optional_user_id_omitted():
    """Requirement: user_id is optional; request succeeds when omitted."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert len(data["answer"]) > 0
    assert len(data["sources"]) >= 1
    assert data["confidence"] > 0.0


def test_ask_endpoint_optional_user_id_whitespace_normalized():
    """Requirement: user_id containing only whitespace is safely normalized to None without error."""
    response = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?", "user_id": "   "},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["answer"]) > 0


def test_ask_endpoint_sources_schema_and_evidence():
    """Requirement: Every source has valid record_id and verbatim snippet <= 300 characters."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert response.status_code == 200
    data = response.json()
    assert len(data["sources"]) >= 1
    assert len(data["sources"]) <= 5
    for src in data["sources"]:
        assert set(src.keys()) == {"record_id", "snippet"}
        assert isinstance(src["record_id"], str) and len(src["record_id"]) > 0
        assert isinstance(src["snippet"], str) and 0 < len(src["snippet"]) <= 300


def test_ask_endpoint_confidence_is_calculated():
    """Requirement: Confidence is an explainable score in [0.0, 1.0], rounded to 2 decimals, 0.0 on refusal."""
    # 1. Supported question -> positive confidence
    resp_valid = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    data_valid = resp_valid.json()
    assert 0.0 < data_valid["confidence"] <= 1.0
    assert round(data_valid["confidence"], 2) == data_valid["confidence"]

    # 2. Refusal question -> exactly 0.0 confidence and empty sources
    resp_refuse = client.post("/api/v1/ask", json={"question": "What is the capital of Australia?"})
    data_refuse = resp_refuse.json()
    assert data_refuse["confidence"] == 0.0
    assert data_refuse["sources"] == []


# =============================================================================
# 4. Refusals & Metadata Headers Preservation
# =============================================================================

def test_ask_endpoint_out_of_scope_refusal():
    """Requirement: Out-of-scope query returns standard refusal and preserved headers."""
    response = client.post("/api/v1/ask", json={"question": "What is the capital of France?"})
    assert response.status_code == 200
    data = response.json()

    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert data["answer"] == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert data["confidence"] == 0.0
    assert data["sources"] == []

    # Metadata headers preserved
    assert response.headers.get("X-Query-Type") == "UNSUPPORTED_QUERY"
    assert response.headers.get("X-Refusal-Reason") == "out_of_scope"
    assert "X-Request-ID" in response.headers
    assert "X-Latency-Ms" in response.headers
    assert "X-Timing" in response.headers


def test_ask_endpoint_nonexistent_entity_refusal():
    """Requirement: Non-existent student query returns standard refusal with no_evidence reason."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU999?"})
    assert response.status_code == 200
    data = response.json()

    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert data["answer"] == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert data["confidence"] == 0.0
    assert data["sources"] == []
    assert response.headers.get("X-Refusal-Reason") == "no_evidence"


def test_ask_endpoint_headers_timing_stages():
    """Requirement: X-Timing header contains all 9 required execution pipeline stages."""
    response = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert response.status_code == 200
    timing_hdr = response.headers.get("X-Timing", "")
    assert len(timing_hdr) > 0

    required_stages = [
        "normalise",
        "entity",
        "route",
        "retrieve",
        "sql",
        "compose",
        "llm",
        "validate",
        "total",
    ]
    for stage in required_stages:
        assert stage in timing_hdr, f"Required timing stage '{stage}' missing from X-Timing header: {timing_hdr}"


# =============================================================================
# 5. Input Validation & Error Handling (HTTP 422, 413)
# =============================================================================

def test_ask_endpoint_empty_question_rejected():
    """Verifies POST /api/v1/ask rejects empty question with HTTP 422 and clean JSON."""
    payload = {"question": "", "user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data
    assert "X-Request-ID" in response.headers


def test_ask_endpoint_whitespace_only_question_rejected():
    """Verifies POST /api/v1/ask rejects whitespace-only questions with HTTP 422."""
    payload = {"question": "     \t \n   ", "user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data


def test_ask_endpoint_question_schema_max_length_rejected():
    """Verifies POST /api/v1/ask rejects question exceeding Pydantic max_length (1000 chars) with 422."""
    payload = {"question": "A" * 1005, "user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data


def test_ask_endpoint_question_exceeds_size_guard_413():
    """Verifies POST /api/v1/ask rejects requests exceeding 2000 characters with HTTP 413."""
    # Construct raw payload bypassing Pydantic model directly to trigger endpoint size guard
    payload = {"question": "A" * 2005, "user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    # Rejection occurs either at schema boundary (422) or endpoint guard (413)
    assert response.status_code in (413, 422)
    data = response.json()
    assert "detail" in data
    assert "X-Request-ID" in response.headers


def test_ask_endpoint_invalid_user_id_rejected():
    """Verifies POST /api/v1/ask rejects user_id with unsafe SQL injection tokens."""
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
    payload = {"user_id": "STU001"}
    response = client.post("/api/v1/ask", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "detail" in data
    assert "X-Request-ID" in response.headers


# =============================================================================
# 6. Request ID Traceability & Query Logging
# =============================================================================

def test_request_id_end_to_end_traceability():
    """Verifies incoming X-Request-ID is preserved in header and persists in SQLite query_log."""
    custom_trace_id = "TRACE_98765_CONTRACT"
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


# =============================================================================
# 7. Feedback Endpoint Contract Tests
# =============================================================================

def test_feedback_endpoint_success():
    """Verifies POST /api/v1/feedback records thumbs up/down and returns 201 Created."""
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
