"""Regression suite for offline local UI & API authentication in strict production mode.

Covers all 12 mandatory authentication & authorization controls:
1. Successful authorized login
2. Invalid credentials
3. Guest public policy query
4. Guest private record denial
5. Authenticated student own-record access
6. Cross-student access denial
7. Forged identity denial
8. Role escalation denial
9. Session expiry
10. Logout
11. Cross-user cache isolation
12. Disabled administrator access
Plus real Streamlit (AppTest + HTTP client) to live Uvicorn FastAPI server requests.
"""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

from fastapi.testclient import TestClient
import pytest

from app.core.auth import (
    cleanup_expired_revoked_tokens,
    create_offline_token,
    reset_login_rate_limiter,
    set_local_user_password,
    verify_offline_token,
)
from app.core.cache import get_question_cache
from app.database.init_db import DEFAULT_DB_PATH
from app.main import app


client = TestClient(app)
TEST_AUTH_SECRET = "local-ui-auth-regression-hmac-secret-key-2026-min32chars"
TEST_SVC_TOKEN = "local-ui-auth-regression-service-token-2026-min32"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def isolated_auth_db(tmp_path, monkeypatch):
    """Copies institutional DB to tmp_path and configures strict offline auth env."""
    temp_db = tmp_path / "institution_auth_test.db"
    shutil.copy2(DEFAULT_DB_PATH, temp_db)

    monkeypatch.setenv("INSTITUTION_DB_PATH", str(temp_db))
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ACCESS_MODE", "strict")
    monkeypatch.setenv("ALLOW_DEMO_TOKENS", "false")
    monkeypatch.setenv("ENABLE_ADMIN", "false")
    monkeypatch.setenv("AUTH_SECRET_KEY", TEST_AUTH_SECRET)
    monkeypatch.setenv("SERVICE_TOKEN", "")
    get_question_cache().clear()
    reset_login_rate_limiter()

    # Provision temporary test credentials purely inside temp_db
    set_local_user_password("student_aarav", "Aarav#Local2026!", is_demo=False, db_path=temp_db)
    set_local_user_password("student_diya", "Diya#Local2026!", is_demo=False, db_path=temp_db)
    set_local_user_password("admin_user", "Admin#Local2026!", is_demo=False, db_path=temp_db)
    set_local_user_password("staff_dean", "Demo#Only2026!", is_demo=True, db_path=temp_db)
    return temp_db


def _set_ui_endpoints(ui_module, base_url: str, service_token: str = "") -> None:
    ui_module.BACKEND_URL = base_url
    ui_module.ASK_ENDPOINT = f"{base_url}/api/v1/ask"
    ui_module.HEALTH_ENDPOINT = f"{base_url}/api/v1/health"
    ui_module.FEEDBACK_ENDPOINT = f"{base_url}/api/v1/feedback"
    ui_module.AUTH_LOGIN_ENDPOINT = f"{base_url}/api/v1/auth/login"
    ui_module.AUTH_LOGOUT_ENDPOINT = f"{base_url}/api/v1/auth/logout"
    ui_module.AUTH_SESSION_ENDPOINT = f"{base_url}/api/v1/auth/session"
    ui_module.ADMIN_DOCUMENTS_ENDPOINT = f"{base_url}/api/v1/admin/documents"
    ui_module.ADMIN_REINDEX_ENDPOINT = f"{base_url}/api/v1/admin/reindex"
    ui_module.ADMIN_STATUS_ENDPOINT = f"{base_url}/api/v1/admin/ingestion-status"
    ui_module.ADMIN_EXCEL_PREVIEW_ENDPOINT = f"{base_url}/api/v1/admin/excel/preview"
    ui_module.ADMIN_EXCEL_COMMIT_ENDPOINT = f"{base_url}/api/v1/admin/excel/commit"
    ui_module.ADMIN_EXCEL_HISTORY_ENDPOINT = f"{base_url}/api/v1/admin/excel/history"
    ui_module.ADMIN_SERVICE_TOKEN = service_token


@contextmanager
def _live_uvicorn_server(db_path: Path, log_path: Path, enable_admin: bool = False, service_token: str = TEST_SVC_TOKEN):
    """Launches a real FastAPI uvicorn process on 127.0.0.1:<port> for Streamlit-to-FastAPI verification."""
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env.update(
        {
            "INSTITUTION_DB_PATH": str(db_path),
            "APP_ENV": "production",
            "ACCESS_MODE": "strict",
            "ALLOW_DEMO_TOKENS": "false",
            "ENABLE_ADMIN": "true" if enable_admin else "false",
            "AUTH_SECRET_KEY": TEST_AUTH_SECRET,
            "SERVICE_TOKEN": service_token,
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_DATASETS_OFFLINE": "1",
            "ANONYMIZED_TELEMETRY": "False",
        }
    )
    log_fh = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.time() + 120.0
        healthy = False
        while time.time() < deadline:
            if proc.poll() is not None:
                log_fh.close()
                raise RuntimeError(f"Live uvicorn exited early ({proc.returncode}): {log_path.read_text(encoding='utf-8')}")
            try:
                with urllib.request.urlopen(f"{base_url}/api/v1/health", timeout=1.0) as resp:
                    if resp.status == 200:
                        healthy = True
                        break
            except Exception:
                time.sleep(0.25)
        if not healthy:
            raise TimeoutError(
                f"Live uvicorn failed to respond on {base_url}/api/v1/health within 120s.\nLog:\n{log_path.read_text(encoding='utf-8')}"
            )
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_fh.close()


# =========================================================================
# 1. Core API Authentication, RBAC & Session Lifecycle Tests (12 Controls)
# =========================================================================

def test_01_and_02_authorized_login_and_invalid_credentials(isolated_auth_db):
    """(1) Authorized login issues revocable bearer token; (2) Invalid/demo creds rejected."""
    res_ok = client.post(
        "/api/v1/auth/login",
        json={"user_id": "student_aarav", "password": "Aarav#Local2026!"},
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["token_type"] == "bearer"
    assert body["user_id"] == "student_aarav"
    assert body["role"] == "student"
    assert body["student_id"] == "STU001"
    assert body["expires_in"] >= 60

    # Session validation returns verified identity
    sess = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert sess.status_code == 200
    assert sess.json()["user_id"] == "student_aarav"
    assert sess.json()["role"] == "student"

    # (2) Wrong password, unknown user, and demo credential in production rejected
    assert client.post("/api/v1/auth/login", json={"user_id": "student_aarav", "password": "WrongPassword!"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"user_id": "unknown_user", "password": "AnyPassword!"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"user_id": "staff_dean", "password": "Demo#Only2026!"}).status_code == 401


def test_03_and_04_guest_public_policy_and_private_record_denial(isolated_auth_db):
    """(3) Guest can query public policy docs; (4) Guest is denied private student records."""
    res_pub = client.post(
        "/api/v1/ask",
        json={"question": "What is the minimum attendance requirement to appear for semester examinations?"},
    )
    assert res_pub.status_code == 200
    pub_body = res_pub.json()
    assert res_pub.headers.get("x-query-type") == "DOCUMENT_QUERY"
    assert pub_body["confidence"] > 0.0
    assert len(pub_body["sources"]) >= 1

    res_priv = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert res_priv.status_code == 200
    assert res_priv.headers.get("x-refusal-reason") == "access_denied"
    assert "9.4" not in res_priv.json()["answer"]
    assert res_priv.json()["confidence"] == 0.0


def test_05_to_08_student_access_forged_identity_and_role_escalation(isolated_auth_db):
    """(5) Student own record allowed; (6) cross-student denied; (7) forged ID & (8) role escalation denied."""
    tok = client.post(
        "/api/v1/auth/login",
        json={"user_id": "student_aarav", "password": "Aarav#Local2026!"},
    ).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # (5) Own record allowed
    own_res = client.post("/api/v1/ask", json={"question": "What is the CGPA of STU001?", "user_id": "student_aarav"}, headers=hdr)
    assert own_res.status_code == 200
    assert "9.4" in own_res.json()["answer"]

    # (6) Cross-student access denied
    other_res = client.post("/api/v1/ask", json={"question": "What is the CGPA of STU002?", "user_id": "student_aarav"}, headers=hdr)
    assert other_res.status_code == 200
    assert other_res.headers.get("x-refusal-reason") == "access_denied"

    # (7) Forged identity claim blocked with 403 / unauthenticated claim blocked with 401
    forged_claim = client.post("/api/v1/ask", json={"question": "What is my CGPA?", "user_id": "student_diya"}, headers=hdr)
    assert forged_claim.status_code == 403
    unauth_claim = client.post("/api/v1/ask", json={"question": "What is my CGPA?", "user_id": "DIR001"})
    assert unauth_claim.status_code == 401

    # (8) Role escalation on login payload ignored; admin endpoint rejects student with 403
    esc_login = client.post(
        "/api/v1/auth/login",
        json={"user_id": "student_aarav", "password": "Aarav#Local2026!", "role": "admin"},
    )
    assert esc_login.status_code == 200
    assert esc_login.json()["role"] == "student"

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ENABLE_ADMIN", "true")
        adm_try = client.get("/api/v1/admin/ingestion-status", headers=hdr)
        assert adm_try.status_code == 403


def test_09_to_11_session_expiry_logout_and_cache_isolation(isolated_auth_db):
    """(9) Expired token fails closed; (10) Logout revokes token; (11) Cache isolated across users."""
    # (9) Session expiry
    expired_tok = create_offline_token(user_id="student_aarav", role="student", expires_in_seconds=-5)
    assert verify_offline_token(expired_tok) is None
    assert client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {expired_tok}"}).status_code == 401

    # (10) Logout invalidates active token
    tok = client.post(
        "/api/v1/auth/login",
        json={"user_id": "student_aarav", "password": "Aarav#Local2026!"},
    ).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # Warm cache with student_aarav reading own STU001 CGPA
    cached_res = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"}, headers=hdr)
    assert cached_res.status_code == 200
    assert "9.4" in cached_res.json()["answer"]

    # Logout revokes jti server-side
    out = client.post("/api/v1/auth/logout", headers=hdr)
    assert out.status_code == 200
    assert client.get("/api/v1/auth/session", headers=hdr).status_code == 401
    assert client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"}, headers=hdr).status_code == 401

    # (11) Cross-user cache isolation: Guest & Diya cannot hit Aarav's cached answer
    guest_after = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert guest_after.headers.get("x-refusal-reason") == "access_denied"
    assert "9.4" not in guest_after.json()["answer"]

    diya_tok = client.post(
        "/api/v1/auth/login",
        json={"user_id": "student_diya", "password": "Diya#Local2026!"},
    ).json()["access_token"]
    diya_after = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?"},
        headers={"Authorization": f"Bearer {diya_tok}"},
    )
    assert diya_after.headers.get("x-refusal-reason") == "access_denied"
    assert "9.4" not in diya_after.json()["answer"]


def test_12_disabled_administrator_access_and_ui_never_mints_tokens(isolated_auth_db):
    """(12) ENABLE_ADMIN=false denies even authenticated admin with 404; UI never imports signing key."""
    adm_tok = client.post(
        "/api/v1/auth/login",
        json={"user_id": "admin_user", "password": "Admin#Local2026!"},
    ).json()["access_token"]
    res_dis = client.get("/api/v1/admin/ingestion-status", headers={"Authorization": f"Bearer {adm_tok}"})
    assert res_dis.status_code == 404

    ui_src = Path("ui/app.py").read_text(encoding="utf-8")
    assert "create_offline_token" not in ui_src
    assert "AUTH_SECRET_KEY" not in ui_src
    assert "Aarav#Local2026!" not in ui_src


# =========================================================================
# 2. Live Streamlit-to-FastAPI HTTP & AppTest End-to-End Verification
# =========================================================================

def test_live_streamlit_client_and_apptest_against_uvicorn(isolated_auth_db, tmp_path, monkeypatch):
    """Verifies real HTTP calls from Streamlit UI (ui/app.py) to a live Uvicorn FastAPI server."""
    from streamlit.testing.v1 import AppTest
    import ui.app as ui_module

    # Ensure UI has zero direct AUTH_SECRET_KEY in env and only uses SERVICE_TOKEN S2S transport
    monkeypatch.setenv("SERVICE_TOKEN", TEST_SVC_TOKEN)
    monkeypatch.delenv("AUTH_SECRET_KEY", raising=False)

    log_path = tmp_path / "uvicorn_live.log"
    ui_script_path = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
    with _live_uvicorn_server(isolated_auth_db, log_path=log_path, enable_admin=False, service_token=TEST_SVC_TOKEN) as base_url:
        _set_ui_endpoints(ui_module, base_url, service_token=TEST_SVC_TOKEN)
        monkeypatch.setenv("BACKEND_URL", base_url)
        ui_module._fetch_backend_health_cached.clear()

        # Verify AppTest boots real ui/app.py against live HTTP server as Guest
        at = AppTest.from_file(ui_script_path, default_timeout=25)
        at.run()
        assert not at.exception
        assert "Guest" in " ".join(m.value for m in at.markdown)

        # Guest chat_input against live Uvicorn in strict mode: private record denied, public allowed
        at.chat_input[0].set_value("What is the CGPA of student STU001?").run()
        assert not at.exception
        all_md_guest = " ".join(m.value for m in at.markdown)
        assert "9.4" not in all_md_guest

        # Run real Streamlit AppTest Sign-In form for student_aarav -> live FastAPI /api/v1/auth/login
        uid_inputs = [ti for ti in at.text_input if "User ID" in (ti.label or "")]
        pwd_inputs = [ti for ti in at.text_input if "Password" in (ti.label or "")]
        assert len(uid_inputs) == 1 and len(pwd_inputs) == 1
        uid_inputs[0].set_value("student_aarav")
        pwd_inputs[0].set_value("Aarav#Local2026!")
        signin_btns = [b for b in at.button if "Sign In" in (b.label or "")]
        assert len(signin_btns) == 1
        signin_btns[0].click().run()
        assert not at.exception
        assert at.session_state["auth_token"]
        assert at.session_state["auth_user"]["user_id"] == "student_aarav"
        assert at.session_state["auth_user"]["role"] == "student"

        # Verify real UI chat_input after Sign-In retrieves authorized STU001 CGPA from live Uvicorn
        at.chat_input[0].set_value("What is the CGPA of student STU001?").run()
        assert not at.exception
        assert "9.4" in " ".join(m.value for m in at.markdown)

        # Student denied STU002 and cannot trigger admin
        tok = at.session_state["auth_token"]
        diya_ans = ui_module.submit_question("What is the CGPA of student STU002?", user_id="student_aarav", auth_token=tok)
        assert diya_ans is not None
        assert diya_ans.get("refusal_reason") == "access_denied"

        adm_deny = ui_module.fetch_admin_ingestion_status("student_aarav", auth_token=tok)
        assert adm_deny.get("code") in (401, 403, 404)

        # Logout via real AppTest Sign Out button -> revokes token server-side
        signout_btns = [b for b in at.button if "Sign Out" in (b.label or "")]
        assert len(signout_btns) == 1
        signout_btns[0].click().run()
        assert "auth_token" not in at.session_state
        assert ui_module.fetch_auth_session(tok) is None

        # Cross-user cache isolation over live HTTP: Guest & Diya cannot access Aarav's cached CGPA
        guest_priv = ui_module.submit_question("What is the CGPA of student STU001?")
        assert guest_priv is not None
        assert guest_priv.get("refusal_reason") == "access_denied"
        assert "9.4" not in guest_priv["answer"]

        diya_login = ui_module.login_user("student_diya", "Diya#Local2026!")
        assert diya_login["ok"] is True
        diya_cross = ui_module.submit_question(
            "What is the CGPA of student STU001?",
            user_id="student_diya",
            auth_token=diya_login["access_token"],
        )
        assert diya_cross is not None
        assert diya_cross.get("refusal_reason") == "access_denied"
        assert "9.4" not in diya_cross["answer"]
        assert ui_module.logout_user(diya_login["access_token"]) is True

        # Guest public query succeeds over live HTTP
        guest_pub = ui_module.submit_question("What is the minimum attendance requirement for semester exams?")
        assert guest_pub is not None
        assert guest_pub.get("confidence", 0.0) > 0.0

        # Admin login verified on live server, still receives 404 while ENABLE_ADMIN=false
        adm_login = ui_module.login_user("admin_user", "Admin#Local2026!")
        assert adm_login["ok"] is True
        assert adm_login["role"] == "admin"
        adm_status = ui_module.fetch_admin_ingestion_status("admin_user", auth_token=adm_login["access_token"])
        assert adm_status.get("code") == 404
        assert ui_module.logout_user(adm_login["access_token"]) is True


def test_13_login_brute_force_rate_limiting_and_password_policy(isolated_auth_db):
    """Repeated failed logins trigger generic HTTP 429 lockout; weak passwords rejected."""
    with pytest.raises(ValueError, match="at least 8"):
        set_local_user_password("student_aarav", "short", db_path=isolated_auth_db)

    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"user_id": "student_aarav", "password": "WrongPassword!"})
        assert r.status_code == 401
        assert r.json()["detail"] == "Invalid user ID or password."

    # 6th attempt must be rate-limited even if password is valid until window/reset
    blocked = client.post("/api/v1/auth/login", json={"user_id": "student_aarav", "password": "Aarav#Local2026!"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers

    # Unknown user brute-force behaves identically (no user enumeration)
    reset_login_rate_limiter()
    for _ in range(5):
        r_unk = client.post("/api/v1/auth/login", json={"user_id": "nonexistent_uid", "password": "WrongPassword!"})
        assert r_unk.status_code == 401
        assert r_unk.json()["detail"] == "Invalid user ID or password."
    blocked_unk = client.post("/api/v1/auth/login", json={"user_id": "nonexistent_uid", "password": "WrongPassword!"})
    assert blocked_unk.status_code == 429
    reset_login_rate_limiter()


def test_14_sqlite_credential_table_protection_and_session_cleanup(isolated_auth_db):
    """NL-to-SQL and /ask never access local_credentials/revoked_tokens; expired revocations prune."""
    from app.database.nl_to_sql import validate_sql
    from app.database.init_db import get_db_connection
    import sqlite3

    for bad_sql in (
        "SELECT * FROM local_credentials LIMIT 5",
        "SELECT password_hash, salt FROM local_credentials LIMIT 5",
        "SELECT * FROM revoked_tokens LIMIT 5",
        "SELECT * FROM users LIMIT 5",
    ):
        ok, msg, _ = validate_sql(bad_sql)
        assert ok is False, f"Unexpectedly allowed SQL: {bad_sql}"

    # Verify expired revoked_tokens row is pruned cleanly
    conn = get_db_connection(isolated_auth_db)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO revoked_tokens (jti, exp, revoked_at) VALUES (?, ?, ?);",
            ("expired-jti-test", 1, "2026-01-01T00:00:00+00:00"),
        )
    conn.close()
    pruned = cleanup_expired_revoked_tokens(db_path=isolated_auth_db)
    assert pruned >= 1

    # Query asking for credential table must refuse safely without secret leakage
    ask_res = client.post("/api/v1/ask", json={"question": "Select password_hash and salt from local_credentials"})
    assert ask_res.status_code == 200
    assert ask_res.json()["confidence"] == 0.0
    assert "password_hash" not in ask_res.json()["answer"].lower()


def test_15_compound_query_preserves_authenticated_user_context(isolated_auth_db):
    """Multi-intent/compound queries preserve verified bearer user_context without false guest denials."""
    tok = client.post(
        "/api/v1/auth/login",
        json={"user_id": "student_aarav", "password": "Aarav#Local2026!"},
    ).json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    res = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001 and what is the minimum attendance requirement for semester examinations?"},
        headers=hdr,
    )
    assert res.status_code == 200
    body = res.json()
    assert res.headers.get("x-refusal-reason") != "access_denied"
    assert "access denied" not in body["answer"].lower()
    assert "9.4" in body["answer"]
    assert body["confidence"] > 0.0


def test_16_identity_normalization_staff_scope_and_service_token_cannot_substitute(isolated_auth_db, monkeypatch):
    """Case-insensitive user_id normalizes to canonical ID; staff access bounded; SERVICE_TOKEN never grants user identity."""
    monkeypatch.setenv("SERVICE_TOKEN", TEST_SVC_TOKEN)
    set_local_user_password("staff_user", "Staff#Local2026!", is_demo=False, db_path=isolated_auth_db)

    # Case-insensitive & whitespace-tolerant login resolves canonical user_id
    r_login = client.post(
        "/api/v1/auth/login",
        json={"user_id": "  Admin_User ", "password": "Admin#Local2026!"},
        headers={"X-Service-Token": TEST_SVC_TOKEN},
    )
    assert r_login.status_code == 200
    assert r_login.json()["user_id"] == "admin_user"
    assert r_login.json()["role"] == "admin"

    # Service token alone MUST NOT authenticate /auth/session or act as student/staff/admin user
    assert client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {TEST_SVC_TOKEN}"}).status_code == 401
    assert client.post(
        "/api/v1/ask",
        json={"question": "What is my CGPA?", "user_id": "student_aarav"},
        headers={"X-Service-Token": TEST_SVC_TOKEN},
    ).status_code == 401
    guest_svc = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?"},
        headers={"X-Service-Token": TEST_SVC_TOKEN},
    )
    assert guest_svc.status_code == 200
    assert guest_svc.headers.get("x-refusal-reason") == "access_denied"
    assert "9.4" not in guest_svc.json()["answer"]

    # Staff can access institutional student records, but cannot access admin endpoints or credential tables
    staff_tok = client.post(
        "/api/v1/auth/login",
        json={"user_id": "STAFF_USER", "password": "Staff#Local2026!"},
        headers={"X-Service-Token": TEST_SVC_TOKEN},
    ).json()["access_token"]
    staff_hdr = {"X-Service-Token": TEST_SVC_TOKEN, "Authorization": f"Bearer {staff_tok}"}
    stu_rec = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU002?"}, headers=staff_hdr)
    assert stu_rec.status_code == 200
    assert "8.7" in stu_rec.json()["answer"]

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ENABLE_ADMIN", "true")
        assert client.get("/api/v1/admin/ingestion-status", headers=staff_hdr).status_code == 403


def test_17_case_collision_fails_closed_and_password_whitespace_is_consistent(isolated_auth_db, monkeypatch):
    """Case-colliding user_ids fail closed without ambiguity; password whitespace semantics match across API and UI."""
    from app.core.auth import verify_local_credentials
    from app.database.init_db import get_db_connection
    import ui.app as ui_module

    # Trailing/leading password whitespace must NOT be stripped in UI or backend
    set_local_user_password("student_aarav", "Aarav#Local2026!", is_demo=False, db_path=isolated_auth_db)
    with _live_uvicorn_server(isolated_auth_db, log_path=isolated_auth_db.parent / "ws_test.log", enable_admin=False, service_token=TEST_SVC_TOKEN) as base_url:
        _set_ui_endpoints(ui_module, base_url, service_token=TEST_SVC_TOKEN)
        assert ui_module.login_user("student_aarav", "Aarav#Local2026!")["ok"] is True
        assert ui_module.login_user("student_aarav", "Aarav#Local2026! ")["ok"] is False

    # Ambiguous case-colliding user_ids in users + local_credentials must fail closed cleanly
    conn = get_db_connection(isolated_auth_db)
    with conn:
        conn.execute(
            "INSERT INTO users (user_id, name, role, student_id, email) VALUES (?, ?, ?, ?, ?);",
            ("Student_Aarav", "Duplicate Case", "staff", None, "dup@institution.edu"),
        )
        conn.execute(
            "INSERT INTO local_credentials (user_id, password_hash, salt, iterations, is_demo, updated_at) "
            "SELECT 'Student_Aarav', password_hash, salt, iterations, 0, updated_at FROM local_credentials WHERE user_id='student_aarav';"
        )
    conn.close()

    with pytest.raises(ValueError, match="Ambiguous user_id"):
        set_local_user_password("student_aarav", "Another#Pass99!", is_demo=False, db_path=isolated_auth_db)
    assert verify_local_credentials("student_aarav", "Aarav#Local2026!", db_path=isolated_auth_db) is None
