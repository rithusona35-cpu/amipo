"""Comprehensive Security and Data Privacy Verification Suite (Phase 1 Remediation).

Verifications for Part D:
1. Missing authentication secret (in production mode, startup and secret retrieval fail safely).
2. Weak or placeholder authentication secrets rejected in production mode.
3. Ephemeral secret generation in development mode when secret is omitted.
4. Invalid, malformed, and non-token strings rejected.
5. Forged, signature-tampered, and payload-tampered tokens rejected.
6. Expired tokens rejected.
7. Demo tokens strictly blocked in production mode even if ALLOW_DEMO_TOKENS=true.
8. Demo tokens accepted only when explicitly enabled in non-production mode.
9. Student access to another student's records denied (SQL layer and API layer).
10. Student access to staff/admin functions denied (HTTP 403 Forbidden).
11. Unauthorized admin requests denied (HTTP 401 Unauthorized).
12. Student impersonation blocked when client-controlled user_id or X-User-Id is altered.
13. Sensitive personal values (phone numbers) redacted in application logs and responses.
"""

import logging
import pytest
from fastapi.testclient import TestClient

from app.core.auth import (
    create_offline_token,
    verify_offline_token,
    get_auth_secret,
    authenticate_and_authorize_request,
    MIN_SECRET_LENGTH,
)
from app.core.config import settings
from app.core.startup_check import check_authentication_security
from app.database.query_templates import (
    AccessDeniedError,
    UserContext,
    query_student_attendance,
    query_student_grades,
)
from app.grounding.validator import validate_grounding, ValidationResult
from app.main import app

client = TestClient(app)

STRONG_SECRET = "institutional-offline-sha256-test-secret-key-32chars"


# =========================================================================
# 1. Authentication Secret Security & Fail-Safe Startup
# =========================================================================
def test_missing_auth_secret_in_production_fails_safely(monkeypatch):
    """In production mode, missing AUTH_SECRET_KEY raises InsecureConfigurationError."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
    monkeypatch.delenv("SERVICE_TOKEN", raising=False)

    with pytest.raises(RuntimeError) as exc_info:
        get_auth_secret()
    assert "InsecureConfigurationError" in str(exc_info.value)
    assert "AUTH_SECRET_KEY is required in production" in str(exc_info.value)

    # Startup self check also fails fast
    chk = check_authentication_security()
    assert chk.status == "FAIL"
    assert "missing in production" in chk.message.lower()


def test_weak_or_short_auth_secret_in_production_rejected(monkeypatch):
    """In production mode, short (< 32 chars) or placeholder secrets are rejected."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_SECRET_KEY", "short_secret_123")

    with pytest.raises(RuntimeError) as exc_info:
        get_auth_secret()
    assert "InsecureConfigurationError" in str(exc_info.value)
    assert f"at least {MIN_SECRET_LENGTH} characters" in str(exc_info.value)

    # Insecure placeholder
    monkeypatch.setenv("AUTH_SECRET_KEY", "amypo_offline_institutional_hmac_secret_key_2026")
    with pytest.raises(RuntimeError) as exc_info2:
        get_auth_secret()
    assert "insecure placeholder" in str(exc_info2.value).lower()


def test_ephemeral_secret_generated_in_development_mode(monkeypatch):
    """In development mode, omitting secret safely generates an ephemeral in-memory secret."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)
    monkeypatch.delenv("SERVICE_TOKEN", raising=False)

    sec = get_auth_secret()
    assert sec is not None
    assert len(sec) == 32

    # Tokens generated with ephemeral secret verify cleanly within same process
    token = create_offline_token("student_aarav", "student")
    ctx = verify_offline_token(token)
    assert ctx is not None
    assert ctx.user_id == "student_aarav"


# =========================================================================
# 2. Token Integrity, Forgery & Expiration
# =========================================================================
def test_invalid_tokens_rejected(monkeypatch):
    """Malformed or non-JWT tokens return None."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)

    assert verify_offline_token("") is None
    assert verify_offline_token(None) is None
    assert verify_offline_token("malformed.singlepart") is None
    assert verify_offline_token("a.b.c.d") is None
    assert verify_offline_token("invalid_header.invalid_payload.invalid_sig") is None


def test_forged_and_tampered_tokens_rejected(monkeypatch):
    """Tampering with token payload, signature, or using wrong secret key fails verification."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)

    valid_token = create_offline_token("student_aarav", "student")
    parts = valid_token.split(".")
    assert len(parts) == 3

    # Tampered signature
    forged_sig_token = f"{parts[0]}.{parts[1]}.bad_signature_bytes_here"
    assert verify_offline_token(forged_sig_token) is None

    # Tampered payload (attempting privilege escalation from student to admin)
    escalated_payload = "eyJzdWIiOiJhZG1pbl91c2VyIiwicm9sZSI6ImFkbWluIn0"  # {"sub":"admin_user","role":"admin"}
    forged_payload_token = f"{parts[0]}.{escalated_payload}.{parts[2]}"
    assert verify_offline_token(forged_payload_token) is None

    # Token signed with completely different secret
    other_secret_token = create_offline_token("student_aarav", "student", secret=b"another_completely_different_key_32_bytes_long!")
    assert verify_offline_token(other_secret_token) is None


def test_expired_tokens_rejected(monkeypatch):
    """Expired tokens are rejected."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)

    expired_token = create_offline_token("student_aarav", "student", expires_in_seconds=-60)
    assert verify_offline_token(expired_token) is None


# =========================================================================
# 3. Demo Token Restrictions
# =========================================================================
def test_demo_tokens_blocked_in_production(monkeypatch):
    """Demo tokens CANNOT activate in production mode, even if ALLOW_DEMO_TOKENS=true."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_DEMO_TOKENS", "true")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)

    assert settings.allow_demo_tokens is False
    assert verify_offline_token("demo_token_admin") is None
    assert verify_offline_token("demo_token_aarav") is None


def test_demo_tokens_require_explicit_enable_in_development(monkeypatch):
    """In development mode, demo tokens are disabled by default and require ALLOW_DEMO_TOKENS=true."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)

    # 1. Disabled by default
    monkeypatch.delenv("ALLOW_DEMO_TOKENS", raising=False)
    assert settings.allow_demo_tokens is False
    assert verify_offline_token("demo_token_admin") is None

    # 2. Explicitly enabled
    monkeypatch.setenv("ALLOW_DEMO_TOKENS", "true")
    assert settings.allow_demo_tokens is True
    admin_ctx = verify_offline_token("demo_token_admin")
    assert admin_ctx is not None
    assert admin_ctx.role == "admin"

    aarav_ctx = verify_offline_token("demo_token_aarav")
    assert aarav_ctx is not None
    assert aarav_ctx.role == "student"
    assert aarav_ctx.linked_student_id == "STU001"


# =========================================================================
# 4. Student Ownership and Role Enforcement
# =========================================================================
def test_student_cannot_access_other_student_records(monkeypatch):
    """Student Aarav (STU001) cannot access student Diya's (STU002) records at SQL or API layer."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)
    monkeypatch.setenv("ACCESS_MODE", "strict")

    ctx_aarav = UserContext(user_id="student_aarav", role="student", linked_student_id="STU001")

    # SQL Layer raises AccessDeniedError
    with pytest.raises(AccessDeniedError):
        query_student_attendance("STU002", user_context=ctx_aarav)

    with pytest.raises(AccessDeniedError):
        query_student_grades("STU002", user_context=ctx_aarav)

    # API Layer returns refusal without disclosing STU002's private data
    aarav_token = create_offline_token("student_aarav", "student")
    res = client.post(
        "/api/v1/ask",
        json={"question": "What is the attendance and CGPA of STU002?", "user_id": "student_aarav"},
        headers={"Authorization": f"Bearer {aarav_token}"},
    )
    assert res.status_code == 200
    answer = res.json()["answer"]
    assert "88%" not in answer  # Diya's attendance must not leak


def test_student_access_to_staff_admin_functions_denied(monkeypatch):
    """Student token cannot access administrative endpoints or functions."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)
    monkeypatch.setenv("ENABLE_ADMIN", "true")

    aarav_token = create_offline_token("student_aarav", "student")
    res = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"Authorization": f"Bearer {aarav_token}"},
    )
    assert res.status_code == 403
    assert "Admin role required" in res.json()["detail"]


def test_unauthorized_admin_requests_rejected(monkeypatch):
    """Unauthenticated requests or requests with invalid tokens to admin endpoints return 401."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)
    monkeypatch.setenv("ENABLE_ADMIN", "true")

    # 1. Missing token
    res1 = client.get("/api/v1/admin/ingestion-status")
    assert res1.status_code == 401

    # 2. Invalid token
    res2 = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"Authorization": "Bearer totally_bogus_token"},
    )
    assert res2.status_code == 401


def test_student_impersonation_blocked(monkeypatch):
    """Authenticated student attempting to spoof another student ID is blocked with 403."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", STRONG_SECRET)
    monkeypatch.setenv("ACCESS_MODE", "strict")

    aarav_token = create_offline_token("student_aarav", "student")

    # Impersonation in JSON body
    res1 = client.post(
        "/api/v1/ask",
        json={"question": "What is my attendance?", "user_id": "student_diya"},
        headers={"Authorization": f"Bearer {aarav_token}"},
    )
    assert res1.status_code == 403
    assert "Impersonation detected" in res1.json()["detail"]

    # Impersonation in X-User-Id header
    res2 = client.post(
        "/api/v1/ask",
        json={"question": "What is my attendance?"},
        headers={
            "Authorization": f"Bearer {aarav_token}",
            "X-User-Id": "student_diya",
        },
    )
    assert res2.status_code == 403
    assert "Impersonation detected" in res2.json()["detail"]


# =========================================================================
# 5. Sensitive Personal Value Protection in Logs and Outputs
# =========================================================================
def test_sensitive_values_not_appearing_in_logs(caplog):
    """Fabricated phone numbers and credentials are redacted in warning logs."""
    caplog.set_level(logging.WARNING)

    # Validate draft answer containing an invented phone number
    draft_with_phone = "Contact the office at 9876543210 for admissions."
    res = validate_grounding(
        draft_answer=draft_with_phone,
        evidence_bundle={"doc1": "Office hours are 9am to 5pm."},
    )
    assert res.is_valid is False
    assert res.rejection_reason == "Fabricated phone number detected."

    # Verify log output does not print raw phone number unredacted
    logged_text = caplog.text
    assert "9876543210" not in logged_text
    assert "987****210" in logged_text or "[REDACTED]" in logged_text
