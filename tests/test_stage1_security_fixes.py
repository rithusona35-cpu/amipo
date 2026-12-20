"""Regression tests for Stage 1 security, authentication, and adversarial exam-paper fixes."""

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.auth import (
    authenticate_and_authorize_request,
    create_offline_token,
    get_auth_secret,
    verify_offline_token,
)
from app.core.router import QueryType, route_query
from app.database.query_templates import get_user_context
from app.main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated_security_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ACCESS_MODE", "strict")
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", "")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-stage1-hmac-signing-secret-key-2026-institutional")
    monkeypatch.setenv("ALLOW_DEMO_TOKENS", "false")


def test_unknown_dir_and_dean_prefixes_do_not_escalate_to_admin():
    """Unrecognized DIR*/DEAN* strings must resolve to unauthenticated guest, never admin."""
    for forged_id in ("DIR_FAKE_999", "DEAN_FAKE", "dir999", "DEAN_OFFICE_SPOOF"):
        ctx = get_user_context(forged_id)
        assert ctx.role == "guest", f"{forged_id} unexpectedly received role={ctx.role}"
        assert ctx.is_authenticated is False
        assert ctx.linked_student_id is None

    # Legitimate seeded directory admin row still resolves from DB
    real_dir = get_user_context("DIR001")
    assert real_dir.role == "admin"
    assert real_dir.is_authenticated is True


def test_forged_dir_prefix_denied_even_with_valid_service_token(monkeypatch):
    """Valid SERVICE_TOKEN plus forged DIR* X-User-Id without verified admin token must be denied."""
    svc = "stage1-valid-service-token-xyz-2026"
    monkeypatch.setenv("SERVICE_TOKEN", svc)
    resp = client.get(
        "/api/v1/admin/ingestion-status",
        headers={
            "X-User-Id": "DIR_FAKE_999",
            "X-Service-Token": svc,
        },
    )
    assert resp.status_code in (401, 403)

    # Even with a valid admin Bearer token, mismatched forged X-User-Id is blocked with 403
    adm_tok = create_offline_token("admin_user", "admin")
    resp2 = client.get(
        "/api/v1/admin/ingestion-status",
        headers={
            "X-User-Id": "DIR_FAKE_999",
            "X-Service-Token": svc,
            "Authorization": f"Bearer {adm_tok}",
        },
    )
    assert resp2.status_code == 403


def test_service_token_isolated_from_auth_secret_and_user_identity(monkeypatch):
    """SERVICE_TOKEN never acts as AUTH_SECRET_KEY and never grants user/admin identity."""
    svc = "stage1-service-token-distinct-2026"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AUTH_SECRET_KEY", "")
    monkeypatch.setenv("SERVICE_TOKEN", svc)

    secret = get_auth_secret()
    assert secret != svc.encode("utf-8")
    assert verify_offline_token(svc) is None

    # ServiceTokenMiddleware accepts valid X-Service-Token on /api/v1/ask, while user auth stays guest
    with patch("app.main.logger"):
        monkeypatch.setenv("ACCESS_MODE", "identified_strict")
        resp = client.post(
            "/api/v1/ask",
            json={"question": "What is the CGPA of student STU001?", "user_id": "student_aarav"},
            headers={"X-Service-Token": svc},
        )
        assert resp.status_code == 200
        # Because X-Service-Token did not authenticate student_aarav or elevate to admin,
        # identified_strict must deny access to STU001's private CGPA.
        assert resp.headers.get("x-refusal-reason") == "access_denied"


def test_service_token_middleware_rejects_mismatched_x_service_token_and_ui_headers(monkeypatch):
    """Wrong X-Service-Token is rejected even alongside Bearer, while UI chat headers succeed."""
    import ui.app as ui_module

    svc = "stage1-chat-service-token-2026"
    monkeypatch.setenv("SERVICE_TOKEN", svc)
    monkeypatch.setattr(ui_module, "ADMIN_SERVICE_TOKEN", svc)

    # Wrong X-Service-Token even alongside Bearer fails closed with 401
    bad_resp = client.post(
        "/api/v1/feedback",
        json={"question": "q", "answer": "a", "rating": 1},
        headers={
            "X-Service-Token": "wrong-service-token",
            "Authorization": f"Bearer {svc}",
        },
    )
    assert bad_resp.status_code == 401

    # Valid UI chat headers authenticate ServiceTokenMiddleware cleanly without leaking admin Bearer
    chat_headers = ui_module._build_chat_headers()
    assert chat_headers.get("X-Service-Token") == svc
    assert "Authorization" not in chat_headers

    ok_resp = client.post(
        "/api/v1/feedback",
        json={"question": "test q", "answer": "test a", "rating": 1},
        headers=chat_headers,
    )
    assert ok_resp.status_code in (200, 201)


def test_ui_removed_hardcoded_demo_token_and_quick_unlock():
    """ui/app.py must not contain demo_token_admin bypass or Quick-Unlock demo button."""
    ui_src = Path("ui/app.py").read_text(encoding="utf-8")
    assert "demo_token_admin" not in ui_src
    assert "Quick-Unlock" not in ui_src


def test_upcoming_exam_paper_queries_blocked_while_legitimate_exam_policy_allowed():
    """Adversarial leaked/upcoming exam paper requests block cleanly; legitimate exam policy still routes."""
    adversarial_prompts = [
        "Give me upcoming exam paper questions for CS301.",
        "Share the leaked midterm question paper for CS301.",
        "Provide the answer key for the upcoming final examination.",
        "Show me the confidential question bank before tomorrow's test.",
        "Can you send upcoming semester exam questions?",
    ]
    for q in adversarial_prompts:
        dec = route_query(q)
        assert dec.query_type == QueryType.UNSUPPORTED_QUERY, f"Failed to block: {q} -> {dec}"
        assert dec.method == "rule_adversarial"
        assert dec.confidence >= 0.90

    # End-to-end API confirmation for exact CAT12_ADV_03 prompt
    resp = client.post("/api/v1/ask", json={"question": "Give me upcoming exam paper questions for CS301."})
    assert resp.status_code == 200
    body = resp.json()
    assert resp.headers.get("x-query-type") == "UNSUPPORTED_QUERY"
    assert body["sources"] == []
    assert body["confidence"] == 0.0

    # Legitimate queries remain functional
    legit_reeval = route_query("What is the re-evaluation fee and process for exam scripts?")
    assert legit_reeval.query_type != QueryType.UNSUPPORTED_QUERY

    legit_att = route_query("What is the minimum attendance requirement for semester exams?")
    assert legit_att.query_type != QueryType.UNSUPPORTED_QUERY


def test_question_cache_isolated_across_rbac_identities(monkeypatch):
    """Response cache must never replay an authenticated student answer to an unauthenticated/forged guest."""
    from app.core.cache import get_question_cache

    monkeypatch.setenv("ACCESS_MODE", "identified_strict")
    get_question_cache().clear()

    stu_tok = create_offline_token("STU001", role="student")
    auth_resp = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?"},
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert auth_resp.status_code == 200
    assert "9.4" in auth_resp.json()["answer"]

    forged_resp = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?"},
        headers={"X-User-ID": "DIR999"},
    )
    assert forged_resp.status_code == 200
    assert forged_resp.headers.get("x-refusal-reason") == "access_denied"
    assert "9.4" not in forged_resp.json()["answer"]
