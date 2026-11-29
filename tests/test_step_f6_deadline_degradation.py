"""Step F6 Verification Suite: Guarantee response within deadline and degrade gracefully.

Tests:
1. Database queries answer deterministically without model call when Ollama is stopped.
2. Document queries engage extractive fallback, returning verbatim supporting sentences with
   citations, lower confidence, and 'X-Degraded: llm_unavailable' header within deadline.
3. Empty retrieval returns refusal sentence immediately without model call.
4. Circuit breaker trips after N consecutive failures and recovers automatically after cooldown.
5. Cold start and warm-up reported with time to first answer.
6. Fault injection (kill Ollama, add artificial latency) under 20 concurrent requests without
   a single unhandled error, empty response, or deadline violation.
"""

import concurrent.futures
import time
from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from app.core.config import settings
from app.llm.circuit_breaker import (
    CircuitBreaker,
    CircuitState,
    OllamaCircuitOpenError,
    get_circuit_breaker,
)
from app.llm.ollama_client import OllamaConnectionError, OllamaTimeoutError
from app.main import app
from app.models.schemas import AskRequest, AskResponse


@pytest.fixture
def client():
    return TestClient(app)


def test_ollama_stopped_database_query_deterministic(client):
    """When Ollama is stopped, database queries answer correctly via deterministic composer."""
    def raise_offline(*args, **kwargs):
        raise OllamaConnectionError("Ollama service down on port 11434")

    with patch("app.llm.ollama_client.OllamaClient.generate", side_effect=raise_offline):
        t0 = time.time()
        resp = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
        dur = time.time() - t0

        assert resp.status_code == 200
        data = resp.json()
        assert "9.4" in data["answer"]
        assert "Aarav Sharma" in data["answer"]
        assert (data.get("query_type") or resp.headers.get("X-Query-Type")) == "DATABASE_QUERY"
        # No degraded header since database query is fully deterministic by design
        assert dur < 2.0, f"Database query exceeded deadline budget: {dur:.2f}s"


def test_ollama_stopped_document_extractive_fallback(client):
    """When Ollama is stopped, document queries use extractive fallback with verbatim cited extracts."""
    def raise_offline(*args, **kwargs):
        raise OllamaConnectionError("Ollama service down on port 11434")

    with patch("app.llm.ollama_client.OllamaClient.generate", side_effect=raise_offline):
        t0 = time.time()
        resp = client.post(
            "/api/v1/ask",
            json={"question": "What is the minimum attendance requirement to write end-semester examinations?"},
        )
        dur = time.time() - t0

        assert resp.status_code == 200
        assert resp.headers.get("X-Degraded") == "llm_unavailable"
        data = resp.json()
        assert (data.get("query_type") or resp.headers.get("X-Query-Type")) == "DEGRADED_MODE"
        assert "75%" in data["answer"]
        assert "attendance_policy" in data["answer"]
        assert len(data["sources"]) > 0
        assert 0.20 <= data["confidence"] <= 0.60
        assert dur < 5.0, f"Extractive fallback exceeded latency: {dur:.2f}s"


def test_empty_retrieval_returns_refusal_without_model_call(client):
    """If retrieval returns nothing above threshold, returns refusal sentence immediately with 0 model calls."""
    mock_llm = MagicMock()

    with patch("app.core.orchestrator.hybrid_search", return_value=[]):
        with patch("app.llm.ollama_client.OllamaClient.generate", mock_llm):
            resp = client.post("/api/v1/ask", json={"question": "What is the attendance policy for astronaut cadet training?"})
            assert resp.status_code == 200
            data = resp.json()
            assert "could not find sufficient information" in data["answer"].lower()
            assert data["confidence"] == 0.0
            assert data["sources"] == []
            mock_llm.assert_not_called()



def test_circuit_breaker_tripping_and_auto_recovery():
    """Circuit breaker trips after consecutive failures, fails fast during cooldown, and recovers automatically."""
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=0.6, name="test_f6_cb")

    assert cb.state == CircuitState.CLOSED
    assert cb.allow_request() is True

    # 1. Record 2 failures -> remains closed
    cb.record_failure(OllamaTimeoutError("Timeout 1"))
    cb.record_failure(OllamaTimeoutError("Timeout 2"))
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failures == 2

    # 2. Record 3rd failure -> trips to OPEN
    cb.record_failure(OllamaTimeoutError("Timeout 3"))
    assert cb.state == CircuitState.OPEN
    assert cb.consecutive_failures == 3

    # Fast fail while OPEN
    assert cb.allow_request() is False

    # 3. Wait for cooldown timeout -> transitions to HALF_OPEN probe
    time.sleep(0.65)
    assert cb.allow_request() is True
    assert cb.state == CircuitState.HALF_OPEN

    # 4. Probe success -> resets to CLOSED
    cb.record_success()
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failures == 0


def test_fault_injection_20_concurrent_requests(client):
    """Tests 20 concurrent requests under Ollama outage fault injection."""
    def raise_offline(*args, **kwargs):
        raise OllamaConnectionError("Fault injection: Ollama killed")

    questions = [
        # 10 Database questions
        ("What is the CGPA of student STU001?", "database"),
        ("What is the attendance percentage of student STU002?", "database"),
        ("What is the package offered by TechNova Systems?", "database"),
        ("What is the CGPA of student STU003?", "database"),
        ("What is the role offered by QuantFin Analytics?", "database"),
        ("What is the CGPA of student STU004?", "database"),
        ("What is the attendance percentage of student STU005?", "database"),
        ("What is the package offered by CloudScale Networks?", "database"),
        ("What is the CGPA of student STU006?", "database"),
        ("What is the role offered by InnoTech Labs?", "database"),
        # 10 Document questions
        ("What is the minimum attendance requirement to write end-semester examinations?", "document"),
        ("What are the rules and fee for medical condonation if attendance is between 65% and 75%?", "document"),
        ("What is the curfew time for students returning to hostels?", "document"),
        ("What is the fee for examination answer sheet re-evaluation?", "document"),
        ("What are the penalties for academic malpractice in examinations?", "document"),
        ("What are the quiet hours in the hostel?", "document"),
        ("What is the annual tuition fee for undergraduate engineering students?", "document"),
        ("What is the attendance concession for sports representatives?", "document"),
        ("What is the maximum fine cap for overdue reserve collection books?", "document"),
        ("What is the minimum attendance requirement for final exams?", "document"),
    ]

    def send_one(item):
        from app.core.auth import create_offline_token
        staff_tok = create_offline_token(user_id="staff_user", role="staff")
        q, q_type = item
        t0 = time.time()
        res = client.post(
            "/api/v1/ask",
            json={"question": q, "user_id": "staff_user"},
            headers={"Authorization": f"Bearer {staff_tok}"},
        )
        elapsed = time.time() - t0
        return {
            "question": q,
            "type": q_type,
            "status_code": res.status_code,
            "elapsed": elapsed,
            "data": res.json() if res.status_code == 200 else {},
            "headers": dict(res.headers),
        }

    with patch("app.llm.ollama_client.OllamaClient.generate", side_effect=raise_offline):
        t_batch_start = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            results = list(executor.map(send_one, questions))
        total_batch_duration = time.time() - t_batch_start

    assert len(results) == 20
    for r in results:
        # None can fail with 500 or crash
        assert r["status_code"] in (200, 503), f"Unexpected status {r['status_code']} for '{r['question']}'"
        assert r["elapsed"] <= settings.per_request_deadline_seconds, (
            f"Request exceeded deadline {settings.per_request_deadline_seconds}s: {r['elapsed']:.2f}s"
        )
        if r["status_code"] == 200:
            data = r["data"]
            assert data.get("answer"), "Answer must not be empty"
            qt_val = data.get("query_type") or r["headers"].get("x-query-type")
            if r["type"] == "database":
                assert qt_val == "DATABASE_QUERY"
            elif r["type"] == "document":
                assert qt_val == "DEGRADED_MODE"
                assert r["headers"].get("x-degraded") == "llm_unavailable"
                assert len(data.get("sources", [])) > 0

    print(f"\n20 concurrent requests under Ollama fault completed in {total_batch_duration:.2f}s total.")


def test_cold_start_and_warmup_reported(client):
    """Verifies that cold start time to first answer is tracked and reported."""
    health_resp = client.get("/api/v1/health")
    assert health_resp.status_code == 200
    h_data = health_resp.json()
    assert "status" in h_data
    # Time to first answer should be recorded once a query has executed
    assert "time_to_first_answer_seconds" in h_data

    ready_resp = client.get("/api/v1/health/readiness")
    assert ready_resp.status_code == 200
    r_data = ready_resp.json()
    assert "cold_start" in r_data.get("components", {})
    assert r_data["components"]["cold_start"]["is_warmed"] is True


def test_ollama_invalid_output_triggers_extractive_fallback(client):
    """When Ollama returns invalid, empty, or error responses, engages extractive fallback cleanly."""
    for invalid_sample in ["", "   ", '{"error": "model out of memory"}', "error: daemon failure", "null", "none"]:
        with patch("app.llm.ollama_client.OllamaClient.generate", return_value=invalid_sample):
            resp = client.post(
                "/api/v1/ask",
                json={"question": "What is the procedure and fee for answer sheet re-evaluation?"},
            )
            assert resp.status_code == 200
            assert resp.headers.get("X-Degraded") == "llm_unavailable"
            data = resp.json()
            assert data["answer"], "Answer must not be empty"
            assert (data.get("query_type") or resp.headers.get("X-Query-Type")) == "DEGRADED_MODE"
            assert len(data.get("sources", [])) > 0
            assert 0.15 <= data.get("confidence", 0.0) <= 0.60


def test_placement_query_deterministic_when_ollama_stopped(client):
    """Placement engine answers deterministically via composer when Ollama is stopped."""
    def raise_offline(*args, **kwargs):
        raise OllamaConnectionError("Ollama killed")

    with patch("app.llm.ollama_client.OllamaClient.generate", side_effect=raise_offline):
        from app.core.auth import create_offline_token
        staff_hdr = {"Authorization": f"Bearer {create_offline_token(user_id='staff_user', role='staff')}"}
        # 1. Eligibility check
        resp1 = client.post(
            "/api/v1/ask",
            json={"question": "Is student STU001 eligible for TechNova Systems?", "user_id": "staff_user"},
            headers=staff_hdr,
        )
        assert resp1.status_code == 200
        d1 = resp1.json()
        assert "Aarav Sharma" in d1["answer"]
        assert "is eligible" in d1["answer"].lower()
        assert len(d1["sources"]) > 0

        # 2. Skill gap
        resp2 = client.post(
            "/api/v1/ask",
            json={"question": "What are the skill gaps for STU001 for DevOps?", "user_id": "staff_user"},
            headers=staff_hdr,
        )
        assert resp2.status_code == 200
        d2 = resp2.json()
        assert "skill gap" in d2["answer"].lower() or "candidate possesses all" in d2["answer"].lower()


def test_fault_injection_added_latency_20_concurrent_requests(client):
    """Tests 20 concurrent requests under Ollama latency fault injection (timeout/delays)."""
    def raise_timeout(*args, **kwargs):
        # Simulate an unresponsive LLM that times out
        time.sleep(0.05)
        raise OllamaTimeoutError("Fault injection: Ollama model execution timeout (slow)")

    questions = [
        # 5 Database questions
        ("What is the CGPA of student STU001?", "database"),
        ("What is the attendance percentage of student STU002?", "database"),
        ("What is the package offered by TechNova Systems?", "database"),
        ("What is the CGPA of student STU003?", "database"),
        ("What is the class schedule for CS301?", "database"),
        # 5 Placement questions
        ("Is student STU001 eligible for TechNova Systems?", "placement"),
        ("Is student STU002 eligible for CoreMech Dynamics?", "placement"),
        ("Which students are eligible for TechNova Systems?", "placement"),
        ("What are the skill gaps for STU001 for DevOps?", "placement"),
        ("Is student STU003 eligible for QuantFin Analytics?", "placement"),
        # 10 Document questions
        ("What is the minimum attendance requirement to write end-semester examinations?", "document"),
        ("What are the rules and fee for medical condonation if attendance is between 65% and 75%?", "document"),
        ("What is the curfew time for students returning to hostels?", "document"),
        ("What is the fee for examination answer sheet re-evaluation?", "document"),
        ("What are the penalties for academic malpractice in examinations?", "document"),
        ("What are the quiet hours in the hostel?", "document"),
        ("What is the annual tuition fee for undergraduate engineering students?", "document"),
        ("What is the attendance concession for sports representatives?", "document"),
        ("What is the maximum fine cap for overdue reserve collection books?", "document"),
        ("What is the minimum attendance requirement for final exams?", "document"),
    ]

    def send_one(item):
        from app.core.auth import create_offline_token
        staff_tok = create_offline_token(user_id="staff_user", role="staff")
        q, q_type = item
        t0 = time.time()
        res = client.post(
            "/api/v1/ask",
            json={"question": q, "user_id": "staff_user"},
            headers={"Authorization": f"Bearer {staff_tok}"},
        )
        elapsed = time.time() - t0
        return {
            "question": q,
            "type": q_type,
            "status_code": res.status_code,
            "elapsed": elapsed,
            "data": res.json() if res.status_code == 200 else {},
            "headers": dict(res.headers),
        }

    with patch("app.llm.ollama_client.OllamaClient.generate", side_effect=raise_timeout):
        t_batch_start = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            results = list(executor.map(send_one, questions))
        total_batch_duration = time.time() - t_batch_start

    assert len(results) == 20
    for r in results:
        assert r["status_code"] in (200, 503), f"Unexpected status {r['status_code']} for '{r['question']}'"
        assert r["elapsed"] <= settings.per_request_deadline_seconds, (
            f"Request exceeded deadline {settings.per_request_deadline_seconds}s: {r['elapsed']:.2f}s"
        )
        if r["status_code"] == 200:
            data = r["data"]
            assert data.get("answer"), "Answer must not be empty"
            if r["type"] == "document":
                assert r["headers"].get("x-degraded") == "llm_unavailable"
                assert len(data.get("sources", [])) > 0
            elif r["type"] in ("database", "placement"):
                # Database and placement answers never degrade; they come from composer directly
                assert r["headers"].get("x-degraded") is None
                assert len(data.get("sources", [])) > 0

    print(f"\n20 concurrent requests under latency fault completed in {total_batch_duration:.2f}s total.")

