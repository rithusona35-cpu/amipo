"""V4.1 Security Regression Suite: Service-token isolation and 11-case admin authorization matrix."""

import io
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.auth import create_offline_token, revoke_offline_token
from app.main import app

client = TestClient(app)
SVC_TOK = "v4-service-app-auth-secret-token-2026-isolated"
AUTH_SEC = "v4-hmac-user-signing-secret-key-at-least-32-chars"


@pytest.fixture(autouse=True)
def _v4_sec_env(monkeypatch, tmp_path):
    from app.core.config import settings
    iso_db = tmp_path / "iso_institution.db"
    shutil.copy2(settings.db_path, iso_db)
    iso_docs = tmp_path / "iso_docs"
    iso_docs.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("INSTITUTION_DB_PATH", str(iso_db))
    monkeypatch.setenv("DB_PATH", str(iso_db))
    monkeypatch.setenv("DOCUMENTS_DIR", str(iso_docs))
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ACCESS_MODE", "strict")
    monkeypatch.setenv("ALLOW_DEMO_TOKENS", "false")
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", SVC_TOK)
    monkeypatch.setenv("AUTH_SECRET_KEY", AUTH_SEC)


@pytest.mark.parametrize(
    "method,path,kwargs_builder",
    [
        ("GET", "/api/v1/admin/ingestion-status", lambda: {}),
        ("POST", "/api/v1/admin/documents", lambda: {"files": {"file": ("p.txt", b"Policy text.", "text/plain")}}),
        ("POST", "/api/v1/admin/reindex", lambda: {"json": {"force_rebuild": False}}),
        ("POST", "/api/v1/admin/excel/preview", lambda: {"files": {"file": ("r.xlsx", b"bad", "application/octet-stream")}}),
        ("POST", "/api/v1/admin/excel/commit?update_policy=skip", lambda: {"files": {"file": ("r.xlsx", b"bad", "application/octet-stream")}}),
        ("GET", "/api/v1/admin/excel/history", lambda: {}),
    ],
)
def test_v4_1_authorization_matrix_across_all_admin_endpoints(monkeypatch, method, path, kwargs_builder):
    """Verifies all unprivileged/invalid callers are rejected on every administrative endpoint."""
    # 1. No authentication -> 401
    res_none = client.request(method, path, **kwargs_builder())
    assert res_none.status_code == 401

    # 2. Invalid service token (even with valid admin Bearer) -> 401
    adm_tok = create_offline_token("admin_user", "admin")
    res_bad_svc = client.request(
        method,
        path,
        headers={"X-Service-Token": "invalid-svc-tok", "Authorization": f"Bearer {adm_tok}"},
        **kwargs_builder(),
    )
    assert res_bad_svc.status_code == 401

    # 3. Service token only (with no Bearer, OR X-User-Id: admin_user, OR Bearer <SERVICE_TOKEN>) -> 401
    res_svc_only = client.request(
        method, path, headers={"X-Service-Token": SVC_TOK}, **kwargs_builder()
    )
    assert res_svc_only.status_code == 401

    res_svc_hdr_id = client.request(
        method, path, headers={"X-Service-Token": SVC_TOK, "X-User-Id": "admin_user"}, **kwargs_builder()
    )
    assert res_svc_hdr_id.status_code == 401

    res_svc_as_bearer = client.request(
        method, path, headers={"Authorization": f"Bearer {SVC_TOK}"}, **kwargs_builder()
    )
    assert res_svc_as_bearer.status_code == 401

    # 4. Guest -> 401
    res_guest = client.request(
        method, path, headers={"X-Service-Token": SVC_TOK, "X-User-Id": "guest_user"}, **kwargs_builder()
    )
    assert res_guest.status_code == 401

    # 5. Student -> 403
    stu_tok = create_offline_token("student_aarav", "student")
    res_stu = client.request(
        method,
        path,
        headers={"X-Service-Token": SVC_TOK, "Authorization": f"Bearer {stu_tok}"},
        **kwargs_builder(),
    )
    assert res_stu.status_code == 403

    # 6. Staff without admin role -> 403
    staff_tok = create_offline_token("staff_user", "staff")
    res_staff = client.request(
        method,
        path,
        headers={"X-Service-Token": SVC_TOK, "Authorization": f"Bearer {staff_tok}"},
        **kwargs_builder(),
    )
    assert res_staff.status_code == 403

    # 7. Forged administrator session / impersonated header -> 401/403
    forged_jwt = create_offline_token("fake_admin_999", "admin")
    res_forged_jwt = client.request(
        method, path, headers={"X-Service-Token": SVC_TOK, "Authorization": f"Bearer {forged_jwt}"}, **kwargs_builder()
    )
    assert res_forged_jwt.status_code in (401, 403)

    res_impersonate = client.request(
        method,
        path,
        headers={"X-Service-Token": SVC_TOK, "Authorization": f"Bearer {adm_tok}", "X-User-Id": "DIR_FAKE"},
        **kwargs_builder(),
    )
    assert res_impersonate.status_code == 403

    # 8. Expired administrator session -> 401
    exp_tok = create_offline_token("admin_user", "admin", expires_in_seconds=-10)
    res_exp = client.request(
        method, path, headers={"X-Service-Token": SVC_TOK, "Authorization": f"Bearer {exp_tok}"}, **kwargs_builder()
    )
    assert res_exp.status_code == 401

    # 9. Revoked administrator session -> 401
    rev_tok = create_offline_token("admin_user", "admin")
    assert revoke_offline_token(rev_tok) is True
    res_rev = client.request(
        method, path, headers={"X-Service-Token": SVC_TOK, "Authorization": f"Bearer {rev_tok}"}, **kwargs_builder()
    )
    assert res_rev.status_code == 401


def test_v4_1_verified_admin_allowed_when_enabled_and_denied_when_disabled(monkeypatch):
    """Verifies verified admin is allowed when ENABLE_ADMIN=true and denied (404) when ENABLE_ADMIN=false."""
    adm_tok = create_offline_token("admin_user", "admin")
    hdrs = {"X-Service-Token": SVC_TOK, "Authorization": f"Bearer {adm_tok}"}

    res_ok = client.get("/api/v1/admin/ingestion-status", headers=hdrs)
    assert res_ok.status_code == 200

    res_hist = client.get("/api/v1/admin/excel/history", headers=hdrs)
    assert res_hist.status_code == 200

    monkeypatch.setenv("ENABLE_ADMIN", "false")
    for path in ("/api/v1/admin/ingestion-status", "/api/v1/admin/excel/history"):
        res_off = client.get(path, headers=hdrs)
        assert res_off.status_code == 404


def test_v4_1_guest_public_qa_still_works_with_service_token():
    """Ordinary guest public QA must still succeed using approved X-Service-Token contract."""
    with patch("app.core.orchestrator.answer_question", return_value={
        "answer": "Minimum attendance is 75%.",
        "confidence": 0.9,
        "citations": [],
        "query_type": "DOCUMENT_QUERY",
        "intent": "policy",
        "timing": {},
    }):
        res = client.post(
            "/api/v1/ask",
            json={"question": "What is the minimum attendance requirement?"},
            headers={"X-Service-Token": SVC_TOK},
        )
        assert res.status_code == 200
