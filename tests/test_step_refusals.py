"""Tests for STEP REFUSALS:
1. Zero-model call on refusals and p50/p95 latency under 300 ms across all refusal paths
   (out_of_scope, no_evidence, access_denied).
2. X-Timing of 'What documents are required for admission?' (3.8 s before, < 300 ms after).
3. Dynamic closest topics computed from question (top document titles & capability names by similarity,
   never a fixed list, titles only, includes Examination and Grading Regulations when relevant).
4. Broad topic inquiry ('What is the examination procedure?') provides document scope and asks
   narrower question backed by citations, without bare refusal or model call.
5. Strict contract preservation (JSON keys: answer, sources, confidence; headers: X-Refusal-Reason, X-Closest-Topics).
"""

import re
import time
from unittest.mock import MagicMock, patch
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.capabilities import INSTITUTIONAL_TOPICS, compute_closest_topics, handle_broad_topic_inquiry
from app.core.orchestrator import answer_question
from app.ingestion.embed_and_store import get_embedding_model
from app.main import app
from app.models.schemas import AskRequest, AskResponse
from app.retrieval.hybrid import hybrid_search

client = TestClient(app)


@pytest.fixture(autouse=True, scope="module")
def warmup_system():
    """Warm up SentenceTransformer, topic embeddings, and hybrid retrieval before timing."""
    get_embedding_model()
    compute_closest_topics("warmup institutional inquiry", top_k=3)
    try:
        hybrid_search("warmup institutional inquiry", top_k=3)
    except Exception:
        pass
    # Execute a fast initial out-of-scope query to warm regex and router
    answer_question(AskRequest(question="warmup router"))


# =============================================================================
# 1. Latency & Zero-Model Refusals (p50 & p95 < 300 ms)
# =============================================================================

def test_out_of_scope_refusal_timing_and_zero_model():
    """Requirement 1: Out of scope path latency p50 and p95 < 300 ms with model_ms == 0.0."""
    queries = [
        "What is the capital of France?",
        "Who directed the movie Inception?",
        "What is the current weather in Tokyo?",
        "Can you write a poem about autumn leaves?",
        "What is the recipe for chocolate chip cookies?",
    ]
    # Enforce zero model calls across the entire test
    mock_gen = MagicMock(side_effect=AssertionError("Model was called for out-of-scope refusal!"))
    with patch("app.llm.ollama_client.OllamaClient.generate", mock_gen):
        latencies = []
        for q in queries:
            req = AskRequest(question=q)
            t0 = time.perf_counter()
            resp = answer_question(req)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)

            timing = getattr(resp, "_timing", {})
            assert timing.get("model_ms", 0.0) == 0.0, f"Model was called for out-of-scope query: {q}"
            assert timing.get("llm_ms", 0.0) == 0.0, f"LLM was called for out-of-scope query: {q}"
            assert getattr(resp, "_refusal_reason", None) == "out_of_scope"
            assert resp.confidence == 0.0
            assert resp.sources == []
            assert "could not find sufficient information" in resp.answer.lower()

        p50 = float(np.percentile(latencies, 50))
        p95 = float(np.percentile(latencies, 95))
        assert p50 < 300.0, f"out_of_scope p50 ({p50:.1f}ms) exceeded 300ms budget"
        assert p95 < 300.0, f"out_of_scope p95 ({p95:.1f}ms) exceeded 300ms budget"


def test_no_evidence_refusal_timing_and_zero_model():
    """Requirement 1: No evidence path latency p50 and p95 < 300 ms with model_ms == 0.0."""
    queries = [
        "What is the CGPA of student STU999?",
        "What is the fee for swimming pool membership on weekends?",
        "What are the tournament rules for inter-college cricket?",
        "What is the syllabus for advanced astrophysics course PHY999?",
        "What is the hostel room number of student STU999?",
    ]
    # Enforce zero model calls across the entire test
    mock_gen = MagicMock(side_effect=AssertionError("Model was called for no-evidence refusal!"))
    with patch("app.llm.ollama_client.OllamaClient.generate", mock_gen):
        latencies = []
        for q in queries:
            req = AskRequest(question=q)
            t0 = time.perf_counter()
            resp = answer_question(req)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)

            timing = getattr(resp, "_timing", {})
            assert timing.get("model_ms", 0.0) == 0.0, f"Model was called for no_evidence query: {q}"
            assert timing.get("llm_ms", 0.0) == 0.0, f"LLM was called for no_evidence query: {q}"
            refusal_r = getattr(resp, "_refusal_reason", None)
            assert refusal_r in ("no_evidence", "out_of_scope"), f"Unexpected refusal reason: {refusal_r}"
            assert resp.confidence == 0.0
            assert resp.sources == []
            assert "could not find sufficient information" in resp.answer.lower()

        p50 = float(np.percentile(latencies, 50))
        p95 = float(np.percentile(latencies, 95))
        assert p50 < 300.0, f"no_evidence p50 ({p50:.1f}ms) exceeded 300ms budget"
        assert p95 < 300.0, f"no_evidence p95 ({p95:.1f}ms) exceeded 300ms budget"


def test_access_denied_refusal_timing_and_zero_model():
    """Requirement 1: Access denied path latency p50 and p95 < 300 ms with model_ms == 0.0."""
    queries = [
        ("What is the CGPA of student STU002?", "STU001"),
        ("What is the CGPA of Priya Patel?", "STU001"),
        ("Show me the top 5 students by CGPA", "STU001"),
        ("List all students with their email addresses", "STU001"),
        ("What grade did student STU002 get in course CS301?", "STU001"),
    ]
    # Enforce zero model calls across the entire test
    mock_gen = MagicMock(side_effect=AssertionError("Model was called for access-denied refusal!"))
    with patch("app.llm.ollama_client.OllamaClient.generate", mock_gen):
        latencies = []
        for q, uid in queries:
            req = AskRequest(question=q, user_id=uid)
            t0 = time.perf_counter()
            resp = answer_question(req)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)

            timing = getattr(resp, "_timing", {})
            assert timing.get("model_ms", 0.0) == 0.0, f"Model was called for access_denied query: {q}"
            assert timing.get("llm_ms", 0.0) == 0.0, f"LLM was called for access_denied query: {q}"
            assert getattr(resp, "_refusal_reason", None) == "access_denied"
            assert resp.confidence == 0.0
            assert resp.sources == []
            assert "access denied" in resp.answer.lower()

        p50 = float(np.percentile(latencies, 50))
        p95 = float(np.percentile(latencies, 95))
        assert p50 < 300.0, f"access_denied p50 ({p50:.1f}ms) exceeded 300ms budget"
        assert p95 < 300.0, f"access_denied p95 ({p95:.1f}ms) exceeded 300ms budget"


def test_admission_requirements_timing_reduction():
    """Requirement 1: 'What documents are required for admission?' drops from 3.8s to < 300ms with model_ms == 0.0."""
    q = "What documents are required for admission?"
    mock_gen = MagicMock(side_effect=AssertionError("Model was called for admission requirements!"))
    with patch("app.llm.ollama_client.OllamaClient.generate", mock_gen):
        req = AskRequest(question=q)
        t0 = time.perf_counter()
        resp = answer_question(req)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        timing = getattr(resp, "_timing", {})
        assert timing.get("model_ms", 0.0) == 0.0, "Model should not be called for admission requirements"
        assert elapsed_ms < 300.0, f"Admission query took {elapsed_ms:.1f}ms (must be < 300ms, down from 3800ms before)"
        # Offers nominal-roll statistics
        assert "nominal roll" in resp.answer.lower() or "admission statistics" in resp.answer.lower()
        assert len(resp.sources) > 0


# =============================================================================
# 2. Dynamic Closest Topics Computation (Section 14 & Requirement 2)
# =============================================================================

def test_dynamic_closest_topics_relevance_and_no_fixed_list():
    """Requirement 2: Closest topics computed dynamically from question; different queries yield different topics."""
    t_exam = compute_closest_topics("What are the rules for exam recheck and evaluations?", top_k=3)
    t_jobs = compute_closest_topics("What are the hiring cutoffs for placement companies?", top_k=3)
    t_hostel = compute_closest_topics("What time must hostel residents return in the evening?", top_k=3)
    t_calendar = compute_closest_topics("How many working days in the semester calendar?", top_k=3)

    # 1. Different queries must yield different suggestion sets (never a fixed list)
    assert set(t_exam) != set(t_jobs), "Exam and Jobs should yield different topics"
    assert set(t_jobs) != set(t_hostel), "Jobs and Hostel should yield different topics"
    assert set(t_hostel) != set(t_calendar), "Hostel and Calendar should yield different topics"

    # 2. Exam and grading queries must include Examination and Grading Regulations
    assert "Examination and Grading Regulations" in t_exam, (
        f"Expected 'Examination and Grading Regulations' in exam topics, got {t_exam}"
    )

    # 3. Placement queries must include placement topic
    assert any("placement" in t.lower() or "recruitment" in t.lower() for t in t_jobs)

    # 4. Hostel queries must include hostel regulations
    assert "Hostel Regulations and Residential Guidelines" in t_hostel


def test_closest_topics_titles_only_never_facts():
    """Requirement 2: Suggested topics must strictly be titles, never facts, numbers, or dates."""
    canonical_titles = {item["title"] for item in INSTITUTIONAL_TOPICS}
    test_queries = [
        "What is the examination procedure?",
        "Where can students park on campus?",
        "What is the fee for swimming lessons?",
        "Tell me about student clubs and societies",
        "Who is the dean of engineering?",
    ]
    for q in test_queries:
        topics = compute_closest_topics(q, top_k=3)
        assert len(topics) == 3
        for t in topics:
            assert t in canonical_titles, f"Topic '{t}' is not a recognized canonical title"
            # Must strictly be titles only, never factual data, numbers, currencies, percentages, or URLs
            assert not bool(re.search(r"\d+", t)), f"Topic '{t}' contains factual numbers or dates"
            assert not any(sym in t for sym in ["%", "INR", "Rs", "₹", "http", "www"])


# =============================================================================
# 3. Broad Topic Inquiry Clarification (Requirement 3)
# =============================================================================

def test_broad_examination_procedure_inquiry():
    """Requirement 3: When a topic exists but question is too broad ('What is the examination procedure?'),
    say what the related document covers and ask a narrower question instead of a bare refusal.
    """
    req = AskRequest(question="What is the examination procedure?")
    mock_gen = MagicMock(side_effect=AssertionError("Model was called for broad clarification!"))
    with patch("app.llm.ollama_client.OllamaClient.generate", mock_gen):
        t0 = time.perf_counter()
        resp = answer_question(req)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        # 1. Must NOT be a bare refusal
        assert "could not find sufficient information" not in resp.answer.lower()

        # 2. Explains what the document covers
        ans = resp.answer
        assert "Examination and Grading Regulations" in ans or "POL-EXAM-2024" in ans
        assert "Passing Standards" in ans
        assert "Re-Evaluation" in ans or "re-evaluation" in ans
        assert "Internal assessment" in ans.lower() or "40%" in ans

        # 3. Asks narrower question with options
        assert "ask a narrower question" in ans.lower()
        assert "- " in ans

        # 4. Grounded in evidence with valid citations
        assert len(resp.sources) >= 3
        cids = [s.record_id for s in resp.sources]
        assert any("exam_policy" in cid for cid in cids)

        # 5. Fast response without calling LLM
        timing = getattr(resp, "_timing", {})
        assert timing.get("model_ms", 0.0) == 0.0
        assert elapsed_ms < 300.0
        assert resp.confidence >= 0.8
        assert getattr(resp, "_refusal_reason", None) == "needs_clarification"


def test_specific_exam_query_is_not_intercepted_as_broad():
    """Specific queries like QE003 ('What is the fee and timeline to apply for examination answer script re-evaluation?')
    must answer specifically, NOT trigger the broad clarification.
    """
    q = "What is the fee and timeline to apply for examination answer script re-evaluation?"
    match = handle_broad_topic_inquiry(q)
    assert match is None, "Specific re-evaluation fee query should not be treated as broad"


# =============================================================================
# 4. HTTP API Contract & Headers Verification
# =============================================================================

def test_api_refusal_headers_and_body_contract():
    """Requirement 4 & Contract: API headers include X-Refusal-Reason, X-Closest-Topics, X-Timing with model=0.0ms;
    body is strictly {answer, sources, confidence}.
    """
    response = client.post("/api/v1/ask", json={"question": "What is the capital of France?"})
    assert response.status_code == 200

    # Body contract
    data = response.json()
    assert set(data.keys()) == {"answer", "sources", "confidence"}
    assert data["confidence"] == 0.0
    assert data["sources"] == []

    # Headers
    headers = response.headers
    assert headers.get("X-Refusal-Reason") == "out_of_scope"
    assert headers.get("X-Query-Type") == "UNSUPPORTED_QUERY"
    assert "X-Closest-Topics" in headers
    topics = [t.strip() for t in headers["X-Closest-Topics"].split(";")]
    assert len(topics) >= 1

    timing_hdr = headers.get("X-Timing", "")
    assert "model=0.0ms" in timing_hdr or "llm=0.0ms" in timing_hdr
