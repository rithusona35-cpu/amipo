"""V4.2 Generalized Semantic Query Planning & Policy-vs-Database Routing Tests."""

import json
import pytest

from app.core.capabilities import get_capability_catalog, invalidate_capability_catalog
from app.core.router import QueryType, is_policy_requirement_query, route_query


def test_policy_cgpa_vs_observed_student_min_cgpa():
    """Policy minimum CGPA requirements must route to DOCUMENT_QUERY, while observed student min CGPA routes to DATABASE_QUERY."""
    policy_queries = [
        "What is the minimum CGPA required for Orion Research Studio admission?",
        "What minimum CGPA is required by the new Quantum Fellowship policy?",
        "What is the minimum CGPA required for campus placement eligibility?",
        "What is budgeted for a regular term exam per semester?",
        "How many hours is the Zenith robotics workshop weekly quota?",
    ]
    for q in policy_queries:
        assert is_policy_requirement_query(q) is True, f"Expected policy req true for: {q}"
        decision = route_query(q)
        assert decision.query_type == QueryType.DOCUMENT_QUERY, (
            f"Expected DOCUMENT_QUERY for '{q}', got {decision.query_type} ({decision.method})"
        )

    db_queries = [
        "What is the minimum CGPA among students?",
        "What is the average CGPA of second-year ECE students?",
        "How many students are enrolled in CSE?",
    ]
    for q in db_queries:
        assert is_policy_requirement_query(q) is False, f"Expected policy req false for: {q}"
        decision = route_query(q)
        assert decision.query_type == QueryType.DATABASE_QUERY, (
            f"Expected DATABASE_QUERY for '{q}', got {decision.query_type} ({decision.method})"
        )


def test_hybrid_policy_and_cohort_routing():
    """Compound policy + cohort/personal questions route to HYBRID_QUERY."""
    hybrid_queries = [
        "Based on the 2026 attendance rule and CSE admitted count, explain eligibility and count.",
        "Does the Autumn 2026 attendance rule keep me exam eligible?",
        "Which students meet the Quantum Fellowship minimum CGPA requirement?",
    ]
    for q in hybrid_queries:
        decision = route_query(q, user_id="student_aarav")
        assert decision.query_type == QueryType.HYBRID_QUERY, (
            f"Expected HYBRID_QUERY for '{q}', got {decision.query_type} ({decision.method})"
        )


def test_dynamic_capability_catalog_registers_newly_indexed_documents(tmp_path, monkeypatch):
    """Unseen newly indexed policy documents automatically register in CapabilityCatalog on invalidation."""
    fake_chunks = [
        {
            "chunk_id": "zenith_fellowship_2026_p1_c0",
            "document_id": "zenith_fellowship_2026",
            "filename": "zenith_fellowship_2026.pdf",
            "document_title": "Zenith Innovation Fellowship Policy 2026",
            "text": "Applicants must maintain 8.40 CGPA and complete 14 weekly lab hours.",
        }
    ]
    chunks_file = tmp_path / "chunks.json"
    chunks_file.write_text(json.dumps(fake_chunks), encoding="utf-8")
    monkeypatch.setenv("CHUNKS_JSON_PATH", str(chunks_file))
    invalidate_capability_catalog()

    try:
        cat = get_capability_catalog(reload=True)
        assert "doc::zenith_fellowship_2026" in cat.items
        assert "zenith" in cat.all_keywords
        assert "fellowship" in cat.all_keywords

        decision = route_query("Tell me about Zenith Innovation Fellowship weekly hours.")
        assert decision.query_type == QueryType.DOCUMENT_QUERY
    finally:
        monkeypatch.delenv("CHUNKS_JSON_PATH", raising=False)
        invalidate_capability_catalog()
