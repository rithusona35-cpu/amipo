"""Automated regression suite verifying Section 14 & 15 bugfixes and guarantees."""

import os
import time
from unittest.mock import MagicMock
import pytest
from fastapi.testclient import TestClient

from app.api.schemas import AskRequest
from app.core.capabilities import get_capability_catalog
from app.core.config import settings
from app.core.hardware import detect_hardware
from app.core.orchestrator import answer_question
from app.core.router import QueryType, route_query
from app.database.query_templates import (
    AccessDeniedError,
    UserContext,
    query_student_attendance,
    query_student_count,
)
from app.llm.ollama_client import get_ollama_client
from app.main import app

client = TestClient(app)


def test_regression_late_refusal_mechanism():
    """Regression: Dissimilar out-of-scope query refuses early; borderline institutional query proceeds to retrieval."""
    dec_oos = route_query("What is the capital of Italy?")
    assert dec_oos.query_type == QueryType.UNSUPPORTED_QUERY
    assert dec_oos.method == "rule_out_of_domain"

    dec_inst = route_query("Does rainy weather change the hostel curfew timing?")
    assert dec_inst.query_type == QueryType.DOCUMENT_QUERY


def test_regression_capability_catalog_overview():
    """Regression: Greeting and capabilities inquiry are built dynamically from domain glossary."""
    cat = get_capability_catalog()
    assert len(cat.canonical_views) >= 6
    assert len(cat.document_policies) >= 4

    res = client.post("/api/v1/ask", json={"question": "hello"})
    assert res.status_code == 200
    assert "Student Academic Profiles" in res.json()["answer"]
    assert "Institutional Regulations & Policies" in res.json()["answer"]


def test_regression_ambiguity_policy_answers_up_to_3_interpretations():
    """Regression: Short attendance question for student caller provides both policy and personal records concisely."""
    req = AskRequest(question="attendance", user_id="student_aarav")
    resp = answer_question(req)

    assert "Interpretation 1" in resp.answer
    assert "Institutional Attendance Policy" in resp.answer
    assert "Interpretation 2" in resp.answer
    assert len(resp.sources) >= 1
    assert getattr(resp, "_refusal_reason", None) is None


def test_regression_ambiguity_policy_clarifying_question_for_over_3_candidates():
    """Regression: Ambiguous entity with > 3 candidates returns single clarifying prompt with options."""
    from app.core.entities import EntityCandidate, EntityType, ResolutionResult, ResolutionStatus
    from app.core.router import RoutingDecision

    cands = [
        EntityCandidate(entity_id=f"STU00{i}", canonical_name=f"Student {i}", entity_type=EntityType.STUDENT, details={"department": "CS", "semester": 6, "cgpa": 8.5})
        for i in range(1, 6)
    ]
    mock_res = ResolutionResult(
        status=ResolutionStatus.AMBIGUOUS,
        raw_query="Sam",
        entity_type=EntityType.STUDENT,
        candidates=cands,
        is_fuzzy=False,
    )
    mock_router = MagicMock(return_value=RoutingDecision(
        query_type=QueryType.DATABASE_QUERY,
        confidence=0.95,
        method="rule_database_slots",
        matched_rule="student_lookup",
        extracted_slots={"student_resolution": mock_res},
        routing_trace={},
    ))
    req = AskRequest(question="What is the CGPA of Sam?")
    resp = answer_question(req, router_fn=mock_router)

    assert resp.query_type == "CLARIFICATION"
    assert "Which one would you like to inquire about?" in resp.answer
    assert getattr(resp, "_refusal_reason", None) == "needs_clarification"


def test_regression_strict_access_mode_aggregates_and_denials(monkeypatch):
    """Regression: In strict mode, aggregate >= aggregate_min_group_size is allowed; other records denied."""
    monkeypatch.setenv("ACCESS_MODE", "strict")
    ctx_stu = UserContext(user_id="student_aarav", role="student", linked_student_id="STU001")

    # Aggregate allowed
    res_count = query_student_count(user_context=ctx_stu)
    assert res_count.row_count > 0
    assert res_count.rows[0]["student_count"] >= settings.aggregate_min_group_size

    # Individual record of another denied
    with pytest.raises(AccessDeniedError) as exc_info:
        query_student_attendance("STU002", user_context=ctx_stu)
    assert exc_info.value.reason == "access_denied"


def test_regression_refusal_header_and_timings(monkeypatch):
    """Regression: X-Refusal-Reason and X-Timing headers are populated correctly."""
    monkeypatch.setenv("ACCESS_MODE", "strict")

    res = client.post("/api/v1/ask", json={"question": "What is the capital of Spain?"})
    assert res.status_code == 200
    assert res.headers.get("X-Refusal-Reason") == "out_of_scope"
    assert "X-Timing" in res.headers
    assert "routing=" in res.headers["X-Timing"]
    assert "total=" in res.headers["X-Timing"]


def test_regression_no_localhost_enforced():
    """Regression: Base URLs enforce 127.0.0.1, never localhost."""
    assert "localhost" not in settings.ollama_base_url
    assert "127.0.0.1" in settings.ollama_base_url
    assert settings.api_host == "127.0.0.1"
    for origin in settings.cors_origins:
        assert "localhost" not in origin


def test_regression_hardware_cached_and_health_liveness():
    """Regression: detect_hardware() returns cached singleton; health endpoint is liveness only."""
    hw1 = detect_hardware()
    hw2 = detect_hardware()
    assert hw1 is hw2

    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
