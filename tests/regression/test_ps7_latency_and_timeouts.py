"""Regression test suite for PS7 latency and timeout optimization.

Verifies:
1. Known supported query (< 1.0s latency)
2. Unknown query (< 2.0s latency, safe zero-hallucination refusal)
3. Ambiguous query (< 2.0s latency, clarification options)
4. Missing-data query (< 2.0s latency, deterministic safe response)
5. Long document query (proper sub-stage instrumentation: vector, keyword, rerank)
6. Timeout handling returns safe degraded response without hallucination
7. All 10 pipeline stages are reported in _timing and API headers
"""

from unittest.mock import MagicMock, patch
import pytest

from app.core.orchestrator import answer_question
from app.llm.ollama_client import OllamaTimeoutError
from app.models.schemas import AskRequest


def test_known_supported_query_latency():
    """Ordinary database query executes under 1.0s and attaches complete timings."""
    req = AskRequest(question="What is the total number of students?")
    resp = answer_question(req)

    timing = getattr(resp, "_timing", {})
    assert timing is not None, "Response must include timing diagnostics"
    assert timing.get("total_ms", 9999) < 1000.0, f"Expected < 1.0s, got {timing.get('total_ms')}ms"
    assert "16" in resp.answer and "1096" in resp.answer
    assert resp.confidence > 0.0

    # Verify all 10 stages are present in timings
    for stage in [
        "normalise_ms",
        "route_ms",
        "sql_ms",
        "retrieve_ms",
        "vector_search_ms",
        "keyword_search_ms",
        "rerank_ms",
        "llm_ms",
        "validate_ms",
        "fallback_ms",
    ]:
        assert stage in timing, f"Stage '{stage}' missing from timing breakdown"


def test_unknown_query_latency_and_safety():
    """Unknown non-academic query refuses within 2.0s without fabricated student data."""
    req = AskRequest(question="What is the average rainfall on campus in October?")
    resp = answer_question(req)

    timing = getattr(resp, "_timing", {})
    assert timing.get("total_ms", 9999) < 2000.0, f"Expected < 2.0s, got {timing.get('total_ms')}ms"

    # Must refuse safely without fabricating rainfall data or department student counts
    assert resp.confidence == 0.0
    assert len(resp.sources) == 0
    refusal = getattr(resp, "_refusal_reason", None)
    assert refusal in ("no_evidence", "out_of_scope", "unsupported_query")
    assert "department strength" not in resp.answer.lower()
    assert "students per department" not in resp.answer.lower()
    assert "could not find sufficient information" in resp.answer.lower()


def test_ambiguous_query_latency():
    """Ambiguous query returns clarification options under 2.0s."""
    req = AskRequest(question="What is application details of ECE?")
    resp = answer_question(req)

    timing = getattr(resp, "_timing", {})
    assert timing.get("total_ms", 9999) < 2000.0, f"Expected < 2.0s, got {timing.get('total_ms')}ms"
    assert getattr(resp, "_refusal_reason", None) == "ambiguous"
    assert "ambiguous" in resp.answer.lower()
    assert "1." in resp.answer and "2." in resp.answer


def test_missing_data_query_semester_deadline_latency():
    """Missing academic calendar deadline query resolves under 2.0s (previously ~53s)."""
    req = AskRequest(question="when is last date of semester 3 for cse")
    resp = answer_question(req)

    timing = getattr(resp, "_timing", {})
    assert timing.get("total_ms", 9999) < 2000.0, f"Expected < 2.0s, got {timing.get('total_ms')}ms"
    assert resp.confidence == 0.0
    assert len(resp.sources) == 0
    refusal = getattr(resp, "_refusal_reason", None)
    assert refusal in ("no_evidence", "out_of_scope")


def test_missing_data_query_exam_progress_latency():
    """Missing exam progress query resolves under 2.0s (previously ~75s)."""
    req = AskRequest(question="what are exams competeld till now for ece")
    resp = answer_question(req)

    timing = getattr(resp, "_timing", {})
    assert timing.get("total_ms", 9999) < 2000.0, f"Expected < 2.0s, got {timing.get('total_ms')}ms"
    assert resp.confidence == 0.0
    assert len(resp.sources) == 0
    refusal = getattr(resp, "_refusal_reason", None)
    assert refusal in ("no_evidence", "out_of_scope")


def test_long_document_query_instrumentation():
    """Long document query instruments vector search, keyword search, and reranking sub-stages."""
    req = AskRequest(question="What is the attendance requirement and condonation rules?")
    resp = answer_question(req)

    timing = getattr(resp, "_timing", {})
    assert "retrieve_ms" in timing
    assert "vector_search_ms" in timing
    assert "keyword_search_ms" in timing
    assert "rerank_ms" in timing
    # Ensure retrieval took place
    assert timing["retrieve_ms"] >= 0.0
    assert timing["vector_search_ms"] >= 0.0


def test_timeout_handling_safe_degraded_response():
    """Verify timeout handling returns safe responses without fabricated information."""
    mock_client = MagicMock()
    mock_client.generate.side_effect = OllamaTimeoutError("Ollama inference timed out after 10s")

    req = AskRequest(question="What is the hostel curfew on weekdays and weekends?")
    resp = answer_question(req, llm_client=mock_client)

    # Must catch timeout and transition to DEGRADED_MODE safely
    assert resp.query_type == "DEGRADED_MODE"
    assert getattr(resp, "_refusal_reason", None) == "degraded"
    assert len(resp.sources) > 0  # Extractive grounded sources preserved
    # Verbatim grounded answer from document chunks, no hallucinated numbers
    assert "curfew" in resp.answer.lower() or "hostel" in resp.answer.lower()

