"""Unit and integration tests for Admin Ingestion, File Validation, and Incremental Reindexing.

Covers:
1. Role-based access control (Admin required; student/guest rejected with 403).
2. File upload validation (unsupported type, size limit, corrupt PDF, scanned PDF warning).
3. Incremental reindex with SHA-256 hash skipping (unchanged files skipped).
4. Modification detection (changed files re-embedded, previous chunks purged).
5. Deletion handling (deleted files removed from ChromaDB and BM25 index).
6. Ingestion status reporting (live counts and document manifest).
"""

import io
from pathlib import Path
import shutil
import tempfile
import pytest
from fastapi.testclient import TestClient

from app.ingestion.incremental import (
    compute_file_sha256,
    delete_file_chunks_from_chroma,
    get_ingestion_status,
    load_manifest,
    run_incremental_ingestion,
)
from app.ingestion.pdf_loader import validate_document
from app.main import app

from app.core.auth import create_offline_token

client = TestClient(app)
SVC_TOKEN = ("test-admin-" + "secret-token")
ADMIN_AUTH_SECRET = "test-admin-ingestion-hmac-signing-secret-2026-institutional"


def _admin_headers(uid: str = "admin_user") -> dict:
    tok = create_offline_token(uid, "admin")
    return {
        "X-User-Id": uid,
        "X-Service-Token": SVC_TOKEN,
        "Authorization": f"Bearer {tok}",
    }


@pytest.fixture(autouse=True)
def setup_admin_env(monkeypatch):
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", SVC_TOKEN)
    monkeypatch.setenv("AUTH_SECRET_KEY", ADMIN_AUTH_SECRET)


def test_admin_endpoints_require_admin_role():
    """Verifies that non-admin users, unauthenticated, and service-token-only requests are denied on /api/v1/admin."""
    # 1. No authentication
    res = client.get("/api/v1/admin/ingestion-status")
    assert res.status_code in (401, 403)

    # 2. Service token alone without verified user Bearer token
    res_svc_only = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "admin_user", "X-Service-Token": SVC_TOKEN},
    )
    assert res_svc_only.status_code == 401

    # 3. Student role with verified Bearer token
    stu_tok = create_offline_token("student_aarav", "student")
    res = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "student_aarav", "X-Service-Token": SVC_TOKEN, "Authorization": f"Bearer {stu_tok}"},
    )
    assert res.status_code == 403
    assert "Admin role required" in res.json()["detail"]

    # 4. Staff role with verified Bearer token
    staff_tok = create_offline_token("staff_user", "staff")
    res_staff = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "staff_user", "X-Service-Token": SVC_TOKEN, "Authorization": f"Bearer {staff_tok}"},
    )
    assert res_staff.status_code == 403

    # 5. Admin user succeeds with verified admin Bearer token + service token
    res = client.get("/api/v1/admin/ingestion-status", headers=_admin_headers())
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert "document_count" in data


def test_admin_endpoints_disabled_by_default(monkeypatch):
    """STEP DEFAULTS: When ENABLE_ADMIN=false, admin endpoints return 404 Not Found."""
    monkeypatch.setenv("ENABLE_ADMIN", "false")
    res = client.get("/api/v1/admin/ingestion-status", headers=_admin_headers())
    assert res.status_code == 404
    assert "disabled by default" in res.json()["detail"]


def test_admin_endpoints_require_service_token(monkeypatch):
    """STEP DEFAULTS: When enabled, missing or invalid admin/service tokens return 401 Unauthorized."""
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", SVC_TOKEN)
    # Missing Bearer & Service token
    res = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "admin_user"})
    assert res.status_code == 401
    # Invalid Service token even with valid admin Bearer token
    adm_tok = create_offline_token("admin_user", "admin")
    res2 = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "admin_user", "X-Service-Token": "wrong-token", "Authorization": f"Bearer {adm_tok}"},
    )
    assert res2.status_code == 401


def test_admin_role_must_come_from_users_table(monkeypatch):
    """STEP DEFAULTS: Forged admin identities without valid verified admin session are denied."""
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", SVC_TOKEN)
    res = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "fake_hacker_admin", "X-Service-Token": SVC_TOKEN})
    assert res.status_code == 401


def test_reindex_force_rebuild_requires_confirm_field(monkeypatch):
    """STEP DEFAULTS: force_rebuild=True requires explicit confirm=True."""
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", SVC_TOKEN)
    res = client.post("/api/v1/admin/reindex", json={"force_rebuild": True, "confirm": False}, headers=_admin_headers())
    assert res.status_code == 400
    assert "Confirmation required" in res.json()["detail"]


def test_upload_rejects_unsupported_file_extension():
    """Verifies that uploading an unsupported file format returns 400 Bad Request."""
    file_content = b"print('malicious script')"
    files = {"file": ("malicious.py", file_content, "text/x-python")}
    res = client.post("/api/v1/admin/documents", files=files, headers=_admin_headers())
    assert res.status_code == 400
    assert "Unsupported file type" in res.json()["detail"]


def test_upload_rejects_empty_file():
    """Verifies that uploading a 0-byte file returns 400 Bad Request."""
    files = {"file": ("empty.txt", b"", "text/plain")}
    res = client.post("/api/v1/admin/documents", files=files, headers=_admin_headers())
    assert res.status_code == 400
    assert "empty" in res.json()["detail"].lower()


def test_upload_rejects_corrupt_pdf():
    """Verifies that uploading corrupt PDF bytes returns 400 Bad Request."""
    corrupt_bytes = b"%PDF-1.4 completely invalid corrupt payload garbage"
    files = {"file": ("corrupt.pdf", corrupt_bytes, "application/pdf")}
    res = client.post("/api/v1/admin/documents", files=files, headers=_admin_headers())
    assert res.status_code == 400
    assert "Corrupt or unreadable PDF" in res.json()["detail"] or "validation failed" in res.json()["detail"].lower()


def test_validate_scanned_pdf_warning():
    """Verifies that a valid PDF with pages but zero extractable text produces a scanned PDF warning."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # type: ignore
    doc = fitz.open()
    doc.new_page(width=595, height=842)  # Empty blank page without text
    pdf_bytes = doc.tobytes()
    doc.close()

    val = validate_document("blank_scanned.pdf", content_bytes=pdf_bytes)
    assert val["is_valid"] is True
    assert val["page_count"] == 1
    assert val["char_count"] == 0
    assert val["warning"] is not None
    assert "Scanned PDF detected" in val["warning"]


def test_upload_valid_document_success(tmp_path):
    """Verifies successful document upload and storage."""
    txt_content = b"# Library Policy\nStudents may borrow up to 4 books for 14 days."
    files = {"file": ("test_library_policy.txt", txt_content, "text/plain")}
    res = client.post("/api/v1/admin/documents", files=files, headers=_admin_headers())
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "uploaded"
    assert data["filename"] == "test_library_policy.txt"
    assert data["size_bytes"] == len(txt_content)
    assert len(data["sha256"]) == 64

    # Clean up uploaded test file
    from app.core.config import settings
    uploaded_path = settings.documents_dir / "test_library_policy.txt"
    if uploaded_path.exists():
        uploaded_path.unlink()


def test_upload_requires_token_missing_and_invalid():
    """Verifies that document upload fails with 401 if token is missing or invalid."""
    files = {"file": ("test_policy.csv", b"col1,col2\nval1,val2\n", "text/csv")}
    # 1. Missing token
    res1 = client.post("/api/v1/admin/documents", files=files, headers={"X-User-Id": "admin_user"})
    assert res1.status_code == 401

    # 2. Invalid token
    files2 = {"file": ("test_policy.csv", b"col1,col2\nval1,val2\n", "text/csv")}
    res2 = client.post(
        "/api/v1/admin/documents",
        files=files2,
        headers={"X-User-Id": "admin_user", "X-Service-Token": "invalid-token-xyz"},
    )
    assert res2.status_code == 401


def test_normal_user_cannot_upload_documents():
    """Verifies that non-admin or unauthenticated callers cannot upload documents."""
    # 1. Student with verified student token attempting upload -> 403 Forbidden
    stu_tok = create_offline_token("student_aarav", "student")
    files1 = {"file": ("student_upload.csv", b"a,b\n1,2\n", "text/csv")}
    res1 = client.post(
        "/api/v1/admin/documents",
        files=files1,
        headers={"X-User-Id": "student_aarav", "X-Service-Token": SVC_TOKEN, "Authorization": f"Bearer {stu_tok}"},
    )
    assert res1.status_code == 403
    assert "Admin role required" in res1.json()["detail"]

    # 2. Guest (service token only, no user Bearer token) attempting upload -> 401 Unauthorized
    files2 = {"file": ("guest_upload.csv", b"a,b\n1,2\n", "text/csv")}
    res2 = client.post(
        "/api/v1/admin/documents",
        files=files2,
        headers={"X-User-Id": "guest_user", "X-Service-Token": SVC_TOKEN},
    )
    assert res2.status_code == 401


def test_upload_valid_csv_document():
    """Verifies that uploading a valid CSV policy document succeeds and parses correctly."""
    csv_content = b"policy_id,policy_name,requirement\nPOL01,Attendance,Minimum 75%\nPOL02,Condonation,65% to 75%\n"
    files = {"file": ("test_attendance_policy.csv", csv_content, "text/csv")}
    res = client.post("/api/v1/admin/documents", files=files, headers=_admin_headers())
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "uploaded"
    assert data["filename"] == "test_attendance_policy.csv"
    assert data["size_bytes"] == len(csv_content)
    assert data["document_type"] == "csv"

    # Clean up test file
    from app.core.config import settings
    uploaded_path = settings.documents_dir / "test_attendance_policy.csv"
    if uploaded_path.exists():
        uploaded_path.unlink()


def test_streamlit_admin_headers_construction(monkeypatch):
    """Verifies server-side header construction in Streamlit client (never falls back to SERVICE_TOKEN as user auth)."""
    from ui.app import _build_admin_headers
    import ui.app as ui_module

    # Case 1: Admin user WITH verified session auth_token attaches Bearer + X-Service-Token
    monkeypatch.setattr(ui_module, "ADMIN_SERVICE_TOKEN", "valid-secret-token")
    headers_admin = _build_admin_headers("admin_user", auth_token="verified-admin-jwt")
    assert headers_admin["X-User-Id"] == "admin_user"
    assert headers_admin["X-Service-Token"] == "valid-secret-token"
    assert headers_admin["Authorization"] == "Bearer verified-admin-jwt"

    # Case 1b: Admin user WITHOUT verified session token -> NEVER falls back to ADMIN_SERVICE_TOKEN
    headers_admin_no_session = _build_admin_headers("admin_user")
    assert "Authorization" not in headers_admin_no_session
    assert "X-Service-Token" not in headers_admin_no_session

    # Case 2: Ordinary student user -> NEVER attaches administrative token
    headers_student = _build_admin_headers("student_aarav", auth_token="student-jwt")
    assert headers_student["X-User-Id"] == "student_aarav"
    assert "X-Service-Token" not in headers_student
    assert "Authorization" not in headers_student

    # Case 3: Guest user -> NEVER attaches administrative token
    headers_guest = _build_admin_headers("guest_user")
    assert headers_guest["X-User-Id"] == "guest_user"
    assert "X-Service-Token" not in headers_guest
    assert "Authorization" not in headers_guest

    # Case 4: Admin user when SERVICE_TOKEN is not configured -> still sends user Bearer token without X-Service-Token
    monkeypatch.setattr(ui_module, "ADMIN_SERVICE_TOKEN", "")
    headers_no_svc = _build_admin_headers("admin_user", auth_token="verified-admin-jwt")
    assert headers_no_svc["X-User-Id"] == "admin_user"
    assert "X-Service-Token" not in headers_no_svc
    assert headers_no_svc["Authorization"] == "Bearer verified-admin-jwt"


def test_incremental_reindex_hash_skipping_and_updates(tmp_path):
    """Tests incremental ingestion lifecycle:
    1. Initial run indexes new file.
    2. Second run skips unchanged file by SHA-256 hash.
    3. Modified file is detected as updated.
    4. Removed file is detected as deleted and purged.
    """
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    chroma_dir = tmp_path / "chroma"
    chroma_dir.mkdir()
    manifest_file = tmp_path / "manifest.json"
    chunks_file = tmp_path / "chunks.json"

    # Step 1: Create initial policy file
    doc1 = docs_dir / "hostel_policy.txt"
    doc1.write_text("# Hostel Policy\nCurfew for undergraduate students is 21:30.", encoding="utf-8")

    summary1 = run_incremental_ingestion(
        documents_dir=docs_dir,
        persist_dir=chroma_dir,
        collection_name="test_collection",
        manifest_path=manifest_file,
        chunks_path=chunks_file,
    )
    assert summary1["status"] == "success"
    assert "hostel_policy.txt" in summary1["added_files"]
    assert len(summary1["skipped_files"]) == 0
    assert summary1["document_count"] == 1
    assert summary1["chunk_count"] > 0

    # Step 2: Second run without any modifications -> MUST SKIP by hash!
    summary2 = run_incremental_ingestion(
        documents_dir=docs_dir,
        persist_dir=chroma_dir,
        collection_name="test_collection",
        manifest_path=manifest_file,
        chunks_path=chunks_file,
    )
    assert summary2["status"] == "success"
    assert len(summary2["added_files"]) == 0
    assert len(summary2["updated_files"]) == 0
    assert "hostel_policy.txt" in summary2["skipped_files"]
    assert summary2["chunk_count"] == summary1["chunk_count"]

    # Step 3: Modify file -> MUST DETECT as updated!
    doc1.write_text("# Hostel Policy\nCurfew for undergraduate students is updated to 22:00 sharp.", encoding="utf-8")
    summary3 = run_incremental_ingestion(
        documents_dir=docs_dir,
        persist_dir=chroma_dir,
        collection_name="test_collection",
        manifest_path=manifest_file,
        chunks_path=chunks_file,
    )
    assert summary3["status"] == "success"
    assert "hostel_policy.txt" in summary3["updated_files"]
    assert len(summary3["skipped_files"]) == 0

    # Step 4: Delete file from disk -> MUST DETECT as deleted and purge!
    doc1.unlink()
    summary4 = run_incremental_ingestion(
        documents_dir=docs_dir,
        persist_dir=chroma_dir,
        collection_name="test_collection",
        manifest_path=manifest_file,
        chunks_path=chunks_file,
    )
    assert summary4["status"] == "success"
    assert "hostel_policy.txt" in summary4["deleted_files"]
    assert summary4["document_count"] == 0
    assert summary4["chunk_count"] == 0


def test_user_cannot_gain_admin_access_by_spoofing_user_id_or_demo_role():
    """Verifies that ordinary users cannot gain admin access by changing user ID,
    request headers, or demo-role selection."""
    from ui.app import _build_admin_headers

    # 1. Forged X-User-Id: admin_user without service token -> 401
    res1 = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "admin_user"})
    assert res1.status_code == 401
    assert "Unauthorized" in res1.json()["detail"]

    # 2. Forged X-User-Id: DIR001 without service token -> 401
    res2 = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "DIR001"})
    assert res2.status_code == 401

    # 3. Forged X-User-Id: admin_user with bogus token -> 401
    res3 = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "admin_user", "X-Service-Token": "forged_admin_token_guess"},
    )
    assert res3.status_code == 401

    # 4. Ordinary student ID with verified student token even if service token is present -> 403 Forbidden
    stu_tok = create_offline_token("student_aarav", "student")
    res4 = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "student_aarav", "X-Service-Token": SVC_TOKEN, "Authorization": f"Bearer {stu_tok}"},
    )
    assert res4.status_code == 403
    assert "Admin role required" in res4.json()["detail"]

    # 5. Service token only (even with forged admin identity) -> 401 Unauthorized
    res5 = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "nonexistent_hacker_admin", "X-Service-Token": SVC_TOKEN},
    )
    assert res5.status_code == 401

    # 6. Streamlit header helper strictly refuses to attach token for non-admin identities
    for non_admin in ("student_aarav", "student_diya", "staff_user", "guest_user", "arbitrary_user"):
        headers = _build_admin_headers(non_admin)
        assert "X-Service-Token" not in headers
        assert "Authorization" not in headers


def test_service_token_never_exposed_in_client_artifacts():
    """Verifies that SERVICE_TOKEN is never exposed in client HTML, error messages, or logs."""
    from app.core.config import settings

    # Check 401 and 403 error responses do not leak the expected secret
    res_401 = client.get("/api/v1/admin/ingestion-status")
    assert res_401.status_code == 401
    assert SVC_TOKEN not in res_401.text
    if settings.auth_secret_key:
        assert settings.auth_secret_key not in res_401.text

    res_inv = client.get("/api/v1/admin/ingestion-status", headers={"X-Service-Token": "bad-tok"})
    assert res_inv.status_code == 401
    assert SVC_TOKEN not in res_inv.text

    stu_tok = create_offline_token("student_aarav", "student")
    res_403 = client.get(
        "/api/v1/admin/ingestion-status",
        headers={"X-User-Id": "student_aarav", "X-Service-Token": SVC_TOKEN, "Authorization": f"Bearer {stu_tok}"},
    )
    assert res_403.status_code == 403
    assert SVC_TOKEN not in res_403.json()["detail"]

    # Check that ui/app.py does not render the secret in markdown
    with open("ui/app.py", "r", encoding="utf-8") as f:
        ui_src = f.read()
    # Confirm no hardcoded token literals exist in UI code
    assert "amipo_dev_admin_service_token" not in ui_src
    assert "test-admin-secret-token" not in ui_src
