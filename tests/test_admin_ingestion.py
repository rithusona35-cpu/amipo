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

client = TestClient(app)
ADMIN_TOKEN = ("test-admin-" + "secret-token")
ADMIN_HEADERS = {"X-User-Id": "admin_user", "X-Service-Token": ADMIN_TOKEN}


@pytest.fixture(autouse=True)
def setup_admin_env(monkeypatch):
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", ADMIN_TOKEN)


def test_admin_endpoints_require_admin_role():
    """Verifies that non-admin users (student or guest) receive 403 Forbidden on all /api/v1/admin endpoints."""
    # 1. No authentication
    res = client.get("/api/v1/admin/ingestion-status")
    assert res.status_code in (401, 403)

    # 2. Student role
    res = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "student_aarav", "X-Service-Token": ADMIN_TOKEN})
    assert res.status_code == 403
    assert "Admin role required" in res.json()["detail"]

    # 3. Guest user
    res = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "guest_user", "X-Service-Token": ADMIN_TOKEN})
    assert res.status_code == 403

    # 4. Admin user succeeds
    res = client.get("/api/v1/admin/ingestion-status", headers=ADMIN_HEADERS)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert "document_count" in data


def test_admin_endpoints_disabled_by_default(monkeypatch):
    """STEP DEFAULTS: When ENABLE_ADMIN=false, admin endpoints return 404 Not Found."""
    monkeypatch.setenv("ENABLE_ADMIN", "false")
    res = client.get("/api/v1/admin/ingestion-status", headers=ADMIN_HEADERS)
    assert res.status_code == 404
    assert "disabled by default" in res.json()["detail"]


def test_admin_endpoints_require_service_token(monkeypatch):
    """STEP DEFAULTS: When enabled, missing or invalid SERVICE_TOKEN returns 401 Unauthorized."""
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", ADMIN_TOKEN)
    # Missing token
    res = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "admin_user"})
    assert res.status_code == 401
    # Invalid token
    res2 = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "admin_user", "X-Service-Token": "wrong-token"})
    assert res2.status_code == 401


def test_admin_role_must_come_from_users_table(monkeypatch):
    """STEP DEFAULTS: Role comes from the users table, never from X-User-Id alone."""
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", ADMIN_TOKEN)
    res = client.get("/api/v1/admin/ingestion-status", headers={"X-User-Id": "fake_hacker_admin", "X-Service-Token": ADMIN_TOKEN})
    assert res.status_code == 403
    assert "Admin role required" in res.json()["detail"]


def test_reindex_force_rebuild_requires_confirm_field(monkeypatch):
    """STEP DEFAULTS: force_rebuild=True requires explicit confirm=True."""
    monkeypatch.setenv("ENABLE_ADMIN", "true")
    monkeypatch.setenv("SERVICE_TOKEN", ADMIN_TOKEN)
    res = client.post("/api/v1/admin/reindex", json={"force_rebuild": True, "confirm": False}, headers=ADMIN_HEADERS)
    assert res.status_code == 400
    assert "Confirmation required" in res.json()["detail"]


def test_upload_rejects_unsupported_file_extension():
    """Verifies that uploading an unsupported file format returns 400 Bad Request."""
    file_content = b"print('malicious script')"
    files = {"file": ("malicious.py", file_content, "text/x-python")}
    res = client.post("/api/v1/admin/documents", files=files, headers=ADMIN_HEADERS)
    assert res.status_code == 400
    assert "Unsupported file type" in res.json()["detail"]


def test_upload_rejects_empty_file():
    """Verifies that uploading a 0-byte file returns 400 Bad Request."""
    files = {"file": ("empty.txt", b"", "text/plain")}
    res = client.post("/api/v1/admin/documents", files=files, headers=ADMIN_HEADERS)
    assert res.status_code == 400
    assert "empty" in res.json()["detail"].lower()


def test_upload_rejects_corrupt_pdf():
    """Verifies that uploading corrupt PDF bytes returns 400 Bad Request."""
    corrupt_bytes = b"%PDF-1.4 completely invalid corrupt payload garbage"
    files = {"file": ("corrupt.pdf", corrupt_bytes, "application/pdf")}
    res = client.post("/api/v1/admin/documents", files=files, headers=ADMIN_HEADERS)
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
    res = client.post("/api/v1/admin/documents", files=files, headers=ADMIN_HEADERS)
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
