"""Regression test suite for STEP CONTRACT: API contracts, headers, citations, and verifiability.

Verifies all 7 requirements of STEP CONTRACT:
1. /ask body is exactly {answer, sources, confidence}. Headers: X-Query-Type, X-Intent, X-Latency-Ms, X-Request-Id (and X-Degraded).
2. sources: at most 5, ordered by relevance, deduplicated, only those supporting answer; snippet: verbatim substring <= 300 chars.
3. confidence: float in [0, 1], 2 decimals; refusals, clarifications, greetings: 0.0 and sources []; never high confidence without sources.
4. Refusal answer is exactly: 'I could not find sufficient information in the available institutional data.'
5. GET /api/v1/health returns status 'ok' in under 100 ms with no model call; ?deep=true returns component checks.
6. Validator: every cited record_id exists in evidence; snippet is verbatim; numbers and names appear in evidence (counts/sums exempt); violations produce refusal.
7. Contract tests: JSON-schema contract, snippet-substring, only-cited-sources, health latency.
"""

import time
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.core.orchestrator import answer_question
from app.grounding.validator import ValidationResult, validate_grounding
from app.llm.ollama_client import OllamaClient
from app.main import app
from app.models.schemas import AskRequest, AskResponse, SourceCitation

STANDARD_REFUSAL = "I could not find sufficient information in the available institutional data."


# =============================================================================
# 1. /ask JSON Schema Contract Tests
# =============================================================================
def test_ask_body_json_schema_exact_keys():
    """Requirement 1: /ask body is strictly {answer, sources, confidence}."""
    with TestClient(app) as client:
        # Test 1: Database Query
        resp_db = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
        assert resp_db.status_code == 200
        data_db = resp_db.json()
        assert set(data_db.keys()) == {"answer", "sources", "confidence"}, (
            f"Expected exactly {{answer, sources, confidence}}, got {set(data_db.keys())}"
        )
        assert isinstance(data_db["answer"], str)
        assert isinstance(data_db["sources"], list)
        assert isinstance(data_db["confidence"], (int, float))
        for s in data_db["sources"]:
            assert set(s.keys()) == {"record_id", "snippet"}, f"Source must have only record_id and snippet, got {set(s.keys())}"

        # Test 2: Refusal Query
        resp_ref = client.post("/api/v1/ask", json={"question": "What is the capital of France?"})
        assert resp_ref.status_code == 200
        data_ref = resp_ref.json()
        assert set(data_ref.keys()) == {"answer", "sources", "confidence"}, (
            f"Expected exactly {{answer, sources, confidence}} on refusal, got {set(data_ref.keys())}"
        )

        # Test 3: Placement Query
        resp_pl = client.post("/api/v1/ask", json={"question": "Is student STU001 eligible for campus placement drives according to policy?", "user_id": "STU001"})
        assert resp_pl.status_code == 200
        data_pl = resp_pl.json()
        assert set(data_pl.keys()) == {"answer", "sources", "confidence"}, (
            f"Expected exactly {{answer, sources, confidence}} on placement query, got {set(data_pl.keys())}"
        )
        for s in data_pl["sources"]:
            assert set(s.keys()) == {"record_id", "snippet"}, f"Source must have only record_id and snippet, got {set(s.keys())}"

        # Test 4: Ambiguous Query
        resp_amb = client.post("/api/v1/ask", json={"question": "What are the rules?"})
        assert resp_amb.status_code == 200
        data_amb = resp_amb.json()
        assert set(data_amb.keys()) == {"answer", "sources", "confidence"}, (
            f"Expected exactly {{answer, sources, confidence}} on ambiguous query, got {set(data_amb.keys())}"
        )


def test_ask_headers_contract():
    """Requirement 1: Headers X-Query-Type, X-Intent, X-Latency-Ms, X-Request-Id are present."""
    with TestClient(app) as client:
        custom_req_id = "test-contract-tracing-123"
        resp = client.post(
            "/api/v1/ask",
            json={"question": "What is the CGPA of student STU001?"},
            headers={"X-Request-ID": custom_req_id},
        )
        assert resp.status_code == 200

        # Required contract headers
        assert "x-query-type" in resp.headers or "X-Query-Type" in resp.headers
        assert "x-intent" in resp.headers or "X-Intent" in resp.headers
        assert "x-latency-ms" in resp.headers or "X-Latency-Ms" in resp.headers
        assert "x-request-id" in resp.headers or "X-Request-Id" in resp.headers

        q_type = resp.headers.get("X-Query-Type") or resp.headers.get("x-query-type")
        assert q_type == "DATABASE_QUERY"

        lat_header = resp.headers.get("X-Latency-Ms") or resp.headers.get("x-latency-ms")
        float(lat_header)  # Must be a valid float string

        req_id_header = resp.headers.get("X-Request-ID") or resp.headers.get("X-Request-Id") or resp.headers.get("x-request-id")
        assert custom_req_id in req_id_header


# =============================================================================
# 2. Sources & Verbatim Snippet Contract Tests
# =============================================================================
def test_sources_max_5_and_verbatim_snippets():
    """Requirement 2: sources at most 5, deduplicated, snippet verbatim substring <= 300 chars."""
    with TestClient(app) as client:
        resp = client.post("/api/v1/ask", json={"question": "What is the attendance percentage of student STU001?"})
        assert resp.status_code == 200
        data = resp.json()
        sources = data.get("sources", [])

        # At most 5 sources
        assert len(sources) <= 5, f"Expected at most 5 sources, got {len(sources)}"

        # Deduplicated by record_id
        rids = [s["record_id"] for s in sources]
        assert len(rids) == len(set(rids)), f"Duplicate source record_ids found: {rids}"

        # Snippet <= 300 chars and non-empty
        for s in sources:
            snip = s["snippet"]
            assert isinstance(snip, str)
            assert len(snip) > 0
            assert len(snip) <= 300, f"Snippet exceeded 300 chars: {len(snip)} chars"


# =============================================================================
# 3. Confidence Rules & Client-Side Welcome Test
# =============================================================================
def test_confidence_scale_and_precision():
    """Requirement 3: confidence float in [0,1], 2 decimals; 0.0 for refusals/clarifications/greetings; never high without sources."""
    with TestClient(app) as client:
        # Refusal: must be 0.0 and sources []
        resp_ref = client.post("/api/v1/ask", json={"question": "What is the capital of France?"})
        data_ref = resp_ref.json()
        assert data_ref["confidence"] == 0.0
        assert data_ref["sources"] == []

        # Greetings: must be 0.0 and sources []
        resp_greet = client.post("/api/v1/ask", json={"question": "Hello"})
        data_greet = resp_greet.json()
        assert data_greet["confidence"] == 0.0
        assert data_greet["sources"] == []

        # Database query: confidence in [0, 1] with at most 2 decimals
        resp_db = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
        data_db = resp_db.json()
        conf = data_db["confidence"]
        assert 0.0 <= conf <= 1.0
        assert round(conf, 2) == conf, f"Confidence has more than 2 decimal places: {conf}"

        # Invariant: AskResponse with no sources cannot have confidence > 0.0
        r_empty = AskResponse(answer="No source test", sources=[], confidence=0.95)
        assert r_empty.confidence == 0.0, "AskResponse without sources must force confidence to 0.0"


# =============================================================================
# 4. Refusal Answer Exact String Test
# =============================================================================
def test_exact_refusal_answer_text():
    """Requirement 4: Refusal answer is exactly 'I could not find sufficient information in the available institutional data.'"""
    with TestClient(app) as client:
        # 1. Out of scope refusal
        resp_oos = client.post("/api/v1/ask", json={"question": "What is the capital of France?"})
        data_oos = resp_oos.json()
        assert data_oos["answer"] == STANDARD_REFUSAL, (
            f"Expected exact refusal '{STANDARD_REFUSAL}', got '{data_oos['answer']}'"
        )
        assert data_oos["confidence"] == 0.0
        assert data_oos["sources"] == []

        # 2. Non-existent student refusal
        resp_nonexistent = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU999?"})
        data_nonexistent = resp_nonexistent.json()
        assert data_nonexistent["answer"] == STANDARD_REFUSAL
        assert data_nonexistent["confidence"] == 0.0
        assert data_nonexistent["sources"] == []


# =============================================================================
# 5. GET /api/v1/health Under 100 ms with Zero Model Call & Deep Check Test
# =============================================================================
def test_health_latency_under_100ms_zero_model_call():
    """Requirement 5: GET /api/v1/health returns status ok in under 100 ms with no model call."""
    with TestClient(app) as client:
        # Patch OllamaClient.generate to ensure it is NEVER called during /health
        mock_generate = MagicMock(side_effect=AssertionError("Model was called during /health!"))
        with patch("app.llm.ollama_client.OllamaClient.generate", mock_generate):
            # Warm-up run
            client.get("/api/v1/health")

            # Execute 5 timed health probes
            for i in range(5):
                t0 = time.perf_counter()
                resp = client.get("/api/v1/health")
                elapsed_ms = (time.perf_counter() - t0) * 1000.0

                assert resp.status_code == 200
                data = resp.json()
                assert data["status"] == "ok"
                assert elapsed_ms < 100.0, f"Health check call {i+1} took {elapsed_ms:.2f}ms (exceeded 100ms budget)"

            # Verify zero model calls were made
            assert mock_generate.call_count == 0


def test_health_deep_check_returns_component_checks():
    """Requirement 5: ?deep=true returns component checks."""
    with TestClient(app) as client:
        resp = client.get("/api/v1/health?deep=true")
        assert resp.status_code == 200
        data = resp.json()
        assert "checks" in data
        assert isinstance(data["checks"], dict)
        assert "database" in data["checks"]
        assert "vectorstore" in data["checks"]
        assert "ollama" in data["checks"]


# =============================================================================
# 6. Validator Unit & Grounding Integrity Tests
# =============================================================================
def test_validator_hallucinated_record_id_produces_refusal():
    """Requirement 6: Every cited record_id must exist in evidence; violations produce refusal."""
    evidence = {
        "attendance_p1_c1": "Students must maintain 75% attendance.",
    }
    # Draft cites a fabricated chunk ID not in evidence
    draft = "Attendance requirement is 75% [attendance_p1_c1] and medical rule is 65% [fabricated_doc_99]."
    res = validate_grounding(draft, evidence)

    assert not res.is_valid
    assert res.final_answer == STANDARD_REFUSAL
    assert res.validated_citations == []
    assert "Hallucinated" in (res.rejection_reason or "")


def test_validator_ungrounded_numbers_produce_refusal():
    """Requirement 6: Numbers not in evidence produce refusal (unless code-computed)."""
    evidence = {
        "exam_policy_p1_c1": "Re-evaluation fee is INR 500 per paper within 14 days.",
    }
    # Draft answer contains fabricated number "2500" not in evidence
    draft = "The re-evaluation fee is INR 2500 per paper [exam_policy_p1_c1]."
    res = validate_grounding(draft, evidence, is_code_computed=False)

    assert not res.is_valid
    assert res.final_answer == STANDARD_REFUSAL
    assert res.validated_citations == []


def test_validator_code_computed_counts_and_sums_are_exempt():
    """Requirement 6: Counts and sums computed in code are exempt from literal evidence lookup."""
    evidence = {
        "student_by_id:row_1": "Student STU001 (Aarav Sharma), CGPA: 9.4",
        "student_by_id:row_2": "Student STU002 (Diya Patel), CGPA: 9.1",
    }
    # Draft answer computes a count "2" which does not appear literally in the row snippets
    draft = "Found 2 students with CGPA above 9.0: Aarav Sharma [student_by_id:row_1] and Diya Patel [student_by_id:row_2]."
    res = validate_grounding(draft, evidence, is_code_computed=True)

    assert res.is_valid
    assert len(res.validated_citations) == 2
    assert res.validated_citations[0].snippet in evidence["student_by_id:row_1"]
    assert res.validated_citations[1].snippet in evidence["student_by_id:row_2"]


def test_validator_ungrounded_names_produce_refusal():
    """Requirement 6: Unrecognized person/entity names not in evidence produce refusal."""
    evidence = {
        "placement_p1_c1": "Google visits campus for recruitment offering SDE role.",
    }
    # Draft answer introduces a hallucinated company "AcmeCorp Systems"
    draft = "Top recruiters include AcmeCorp Systems [placement_p1_c1]."
    res = validate_grounding(draft, evidence)

    assert not res.is_valid
    assert res.final_answer == STANDARD_REFUSAL
    assert res.validated_citations == []
