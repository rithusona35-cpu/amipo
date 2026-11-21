"""End-to-end flow and UI component tests for Streamlit frontend and FastAPI backend integration.

Verifies:
User question → FastAPI → Router → Evidence retrieval → Ollama → Citation validation → API response → Streamlit display.
"""

import json
from unittest.mock import patch, MagicMock
import pytest
from fastapi.testclient import TestClient

from app.main import app
from ui.app import (
    CONFIDENCE_TOOLTIP,
    parse_citation,
    check_sources_coverage,
    determine_route,
    highlight_cited_sentence,
    is_db_record,
    is_doc_record,
)


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


# ==============================================================================
# 1. Full End-to-End Flow: FastAPI -> Router -> Retrieval/SQL -> Grounding -> UI
# ==============================================================================

def test_full_flow_database_query(client):
    """Verifies end-to-end flow for a database question:
    User Question -> FastAPI -> Router -> SQL -> Grounding -> API Response -> Streamlit UI parsing.
    """
    resp = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert resp.status_code == 200

    data = resp.json()
    assert "answer" in data
    assert "sources" in data
    assert "confidence" in data
    assert len(data["sources"]) >= 1
    assert data["confidence"] > 0.0

    # UI Header extraction
    query_type = resp.headers.get("x-query-type")
    assert query_type == "DATABASE_QUERY"

    # UI Route determination
    route = determine_route(data["sources"], data["confidence"], data["answer"], query_type=query_type)
    assert route["type"] == "DATABASE"
    assert "DATABASE_QUERY" in route["label"]
    assert route["css"] == "badge-route-db"

    # UI Source parsing
    for s in data["sources"]:
        meta = parse_citation(s["record_id"], s["snippet"])
        assert meta["type"] == "database"
        assert meta["file"] == "institution.db"
        assert "STU001" in meta["scope"] or "students" in meta["scope"]


def test_full_flow_unsupported_query(client):
    """Verifies end-to-end flow for an unsupported question:
    User Question -> FastAPI -> Router -> Refusal -> API Response -> Streamlit UI parsing.
    """
    resp = client.post("/api/v1/ask", json={"question": "What is the capital of France?"})
    assert resp.status_code == 200

    data = resp.json()
    assert "could not find sufficient information" in data["answer"].lower()
    assert data["sources"] == []
    assert data["confidence"] == 0.0

    # UI Header extraction
    query_type = resp.headers.get("x-query-type")
    refusal_reason = resp.headers.get("x-refusal-reason")
    assert query_type == "UNSUPPORTED_QUERY"
    assert refusal_reason == "out_of_scope"

    # UI Route determination
    route = determine_route(data["sources"], data["confidence"], data["answer"], query_type=query_type)
    assert route["type"] == "REFUSAL"
    assert "UNSUPPORTED" in route["label"]
    assert route["css"] == "badge-route-unsupported"


def test_full_flow_document_query(client):
    """Verifies end-to-end flow for a document policy question."""
    resp = client.post(
        "/api/v1/ask",
        json={"question": "What is the minimum attendance requirement to write end-semester exams according to regulations?"},
    )
    assert resp.status_code == 200

    data = resp.json()
    assert "answer" in data
    assert "sources" in data
    assert "confidence" in data

    query_type = resp.headers.get("x-query-type")
    assert query_type in ("DOCUMENT_QUERY", "HYBRID_QUERY")

    route = determine_route(data["sources"], data["confidence"], data["answer"], query_type=query_type)
    assert route["type"] in ("DOCUMENT", "HYBRID")


# ==============================================================================
# 2. UI Component & Formatting Unit Tests
# ==============================================================================

def test_confidence_tooltip_and_formula():
    """Verifies that the Streamlit tooltip reflects the official audited confidence formula."""
    assert "Explainable Confidence Formula:" in CONFIDENCE_TOOLTIP
    assert "0.20 * Retrieval Sim" in CONFIDENCE_TOOLTIP
    assert "0.15 * Source Agreement" in CONFIDENCE_TOOLTIP
    assert "0.20 * Validator Result" in CONFIDENCE_TOOLTIP
    assert "0.15 * Intent Match" in CONFIDENCE_TOOLTIP
    assert "0.15 * Interpretation Certainty" in CONFIDENCE_TOOLTIP
    assert "0.15 * Numeric Support" in CONFIDENCE_TOOLTIP
    assert "Hard zero" in CONFIDENCE_TOOLTIP


def test_determine_route_with_query_type_override():
    """Verifies that determine_route respects backend header metadata when present."""
    # Backend reports DATABASE_QUERY explicitly
    route_db = determine_route([], 0.85, "Some answer", query_type="DATABASE_QUERY")
    assert route_db["type"] == "DATABASE"
    assert route_db["css"] == "badge-route-db"

    # Backend reports DOCUMENT_QUERY explicitly
    route_doc = determine_route([], 0.85, "Some policy answer", query_type="DOCUMENT_QUERY")
    assert route_doc["type"] == "DOCUMENT"
    assert route_doc["css"] == "badge-route-doc"

    # Backend reports HYBRID_QUERY explicitly
    route_hyb = determine_route([], 0.85, "Some hybrid answer", query_type="HYBRID_QUERY")
    assert route_hyb["type"] == "HYBRID"
    assert route_hyb["css"] == "badge-route-hybrid"

    # Refusal override on zero confidence or refusal phrase
    route_ref = determine_route([], 0.0, "I could not find sufficient information in the available institutional data.")
    assert route_ref["type"] == "REFUSAL"
    assert route_ref["css"] == "badge-route-unsupported"


def test_highlight_cited_sentence_html_safety():
    """Verifies that snippet highlighting escapes HTML to prevent XSS while highlighting facts."""
    snippet_raw = "Attendance for STU001 <must> be >= 75% in CS301 & EC301."
    answer = "Student STU001 has 75% attendance in CS301."

    highlighted = highlight_cited_sentence(snippet_raw, answer)
    # Ensure raw HTML angle brackets are safely escaped
    assert "<must>" not in highlighted
    assert "&lt;must&gt;" in highlighted
    # Ensure highlight spans exist for matching factual tokens
    assert '<span class="highlight-cite">' in highlighted
    assert "STU001" in highlighted
    assert "75%" in highlighted


def test_check_sources_coverage_logic():
    """Verifies source coverage verification detects unsupported factual claims."""
    # Fully grounded
    ok, msg = check_sources_coverage(
        answer="STU001 has CGPA 9.4 and attendance 85%.",
        sources=[
            {"record_id": "students:STU001", "snippet": "cgpa=9.4"},
            {"record_id": "attendance:STU001", "snippet": "attendance_percentage=85%"},
        ],
    )
    assert ok is True
    assert "fully covered" in msg

    # Ungrounded number in answer
    not_ok, msg_err = check_sources_coverage(
        answer="STU001 has CGPA 9.9 and attendance 99%.",
        sources=[
            {"record_id": "students:STU001", "snippet": "cgpa=9.4"},
        ],
    )
    assert not_ok is False
    assert "ungrounded numbers" in msg_err


def test_parse_citation_distinction():
    """Verifies that parse_citation distinguishes table records, aggregates, and doc chunks."""
    doc_cite = parse_citation("academic_regulations_2024_p2_c1", "minimum 75% attendance")
    assert doc_cite["type"] == "document"
    assert doc_cite["file"] == "academic_regulations_2024.pdf"
    assert "Page 2" in doc_cite["scope"]

    db_cite = parse_citation("grades:STU001:CS301", "grade=O credits=4")
    assert db_cite["type"] == "database"
    assert db_cite["file"] == "institution.db"
    assert "Table: grades" in db_cite["scope"]

    agg_cite = parse_citation("agg:v_students:count:all", "total count = 16")
    assert agg_cite["type"] == "database"
    assert "View: v_students" in agg_cite["scope"]
