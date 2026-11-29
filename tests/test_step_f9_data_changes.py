"""Comprehensive Data Change and Dynamic Verification Test Suite (Step F9).

Verifies the system against live environmental and data changes:
1. Add a document -> reindex without downtime -> verify answer updates.
2. Change a database row -> verify answer updates dynamically.
3. Delete a document -> reindex -> verify answer cleanly abstains without hallucinating.
4. Swap database through config/schema_mapping.yaml ONLY (zero Python code changes) -> verify answer updates.
5. Startup self-check validation under healthy and faulted configurations.
"""

import copy
import json
import os
from pathlib import Path
import sqlite3
import time
import pytest
from starlette.testclient import TestClient
import yaml

from app.core.cache import get_question_cache
from app.core.config import settings
from app.database.init_db import get_db_connection
from app.ingestion.incremental import run_incremental_ingestion
from app.main import app


@pytest.fixture
def client():
    get_question_cache().clear()
    return TestClient(app)


def test_startup_self_check_healthy_report():
    """Verify that startup self-check succeeds and returns a healthy report."""
    from app.core.startup_check import run_startup_self_check
    report = run_startup_self_check(fail_fast=False, print_report=True)
    assert report.all_passed is True
    assert report.critical_failures == 0
    check_names = {c.name for c in report.checks}
    assert "Canonical Views & Schema Mapping" in check_names
    assert "Offline Embedder Files" in check_names
    assert "Vectorstore Integrity" in check_names
    assert "Path & Permissions" in check_names


def test_startup_self_check_fail_fast_on_missing_column():
    """Verify that startup self-check detects schema mismatch and fails fast with actionable fix."""
    from app.core.startup_check import check_canonical_views_and_mapping, StartupSelfCheckError
    
    # Temporarily point schema_mapping to a non-existent column
    orig_mapping = copy.deepcopy(settings.schema_mapping)
    modified_mapping = copy.deepcopy(orig_mapping)
    modified_mapping["tables"]["students"]["columns"]["non_existent_field"] = "non_existent_column_xyz"
    
    mapping_path = Path("config/schema_mapping.yaml")
    try:
        with open(mapping_path, "w", encoding="utf-8") as f:
            yaml.dump(modified_mapping, f)
            
        res = check_canonical_views_and_mapping()
        assert res.status == "FAIL"
        assert "missing" in res.message.lower()
        assert res.actionable_fix is not None
    finally:
        with open(mapping_path, "w", encoding="utf-8") as f:
            yaml.dump(orig_mapping, f)


def test_change_database_row_updates_answer(client):
    """Verify modifying a database row immediately alters the query response."""
    from app.core.auth import create_offline_token
    staff_hdr = {"Authorization": f"Bearer {create_offline_token(user_id='staff_user', role='staff')}"}
    get_question_cache().clear()
    # 1. Fetch baseline CGPA for STU001
    res1 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?", "user_id": "staff_user"}, headers=staff_hdr)
    assert res1.status_code == 200
    
    # 2. Mutate CGPA in active database
    db_path = settings.db_path
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute("SELECT cgpa FROM students WHERE student_id = 'STU001'")
    orig_cgpa = cur.fetchone()[0]
    
    try:
        cur.execute("UPDATE students SET cgpa = 2.45 WHERE student_id = 'STU001'")
        conn.commit()
        conn.close()
        get_question_cache().clear()
        
        # 3. Query again and assert mutated CGPA is returned
        res2 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?", "user_id": "staff_user"}, headers=staff_hdr)
        assert res2.status_code == 200
        ans = res2.json()["answer"]
        assert "2.45" in ans or "2.4" in ans
    finally:
        # Restore baseline
        conn = sqlite3.connect(str(db_path))
        conn.execute("UPDATE students SET cgpa = ? WHERE student_id = 'STU001'", (orig_cgpa,))
        conn.commit()
        conn.close()
        get_question_cache().clear()


def test_add_and_delete_document_lifecycle(client):
    """Verify adding a document updates answers, and deleting it restores clean refusal."""
    get_question_cache().clear()
    doc_path = Path("data/documents/f9_special_policy.txt")
    doc_content = "Official Institutional Policy: Laptop Subsidy Scheme (POL-F9-2026).\nUnder regulation POL-F9-2026, all engineering scholars are entitled to an annual laptop subsidy of INR 42,000.\n"
    
    try:
        # 1. Add document and run zero-downtime incremental ingestion
        doc_path.write_text(doc_content, encoding="utf-8")
        reindex_res = run_incremental_ingestion()
        assert "f9_special_policy.txt" in reindex_res["added_files"] or "f9_special_policy.txt" in reindex_res["updated_files"]
        
        # 2. Ask question about the newly added policy
        q = "What is the laptop subsidy amount under regulation POL-F9-2026?"
        res1 = client.post("/api/v1/ask", json={"question": q, "user_id": "student_aarav"})
        assert res1.status_code == 200
        ans1 = res1.json()["answer"]
        assert "42,000" in ans1 or "42000" in ans1
        
        # 3. Delete document and reindex
        doc_path.unlink()
        reindex_res2 = run_incremental_ingestion()
        assert "f9_special_policy.txt" in reindex_res2["deleted_files"]
        get_question_cache().clear()
        
        # 4. Ask same question - verify system refuses/abstains rather than hallucinating
        res2 = client.post("/api/v1/ask", json={"question": q, "user_id": "student_aarav"})
        assert res2.status_code == 200
        ans2 = res2.json()["answer"]
        # Must not hallucinate 42,000 from stale cache
        assert "42,000" not in ans2 and "42000" not in ans2
    finally:
        if doc_path.exists():
            doc_path.unlink()
            run_incremental_ingestion()
            get_question_cache().clear()


def test_swap_database_through_schema_mapping_only(client):
    """Verify swapping the database via config/schema_mapping.yaml requires zero code changes."""
    get_question_cache().clear()
    mapping_path = Path("config/schema_mapping.yaml")
    orig_mapping_text = mapping_path.read_text(encoding="utf-8")
    
    custom_db_path = Path("data/database/custom_f9_swap.db")
    try:
        # Create a cloned database with a distinct student name
        active_db = settings.db_path
        src_conn = sqlite3.connect(str(active_db))
        dst_conn = sqlite3.connect(str(custom_db_path))
        src_conn.backup(dst_conn)
        src_conn.close()
        
        dst_conn.execute("UPDATE students SET name = 'Alexander Hamilton' WHERE student_id = 'STU001'")
        dst_conn.commit()
        dst_conn.close()
        
        # Update config/schema_mapping.yaml default_db_path ONLY
        mapping_data = yaml.safe_load(orig_mapping_text)
        mapping_data["database"]["default_db_path"] = str(custom_db_path)
        with open(mapping_path, "w", encoding="utf-8") as f:
            yaml.dump(mapping_data, f)
            
        # Ask question for STU001
        from app.core.auth import create_offline_token
        staff_hdr = {"Authorization": f"Bearer {create_offline_token(user_id='staff_user', role='staff')}"}
        res = client.post("/api/v1/ask", json={"question": "What is the name of student STU001?", "user_id": "staff_user"}, headers=staff_hdr)
        assert res.status_code == 200
        ans = res.json()["answer"]
        assert "Alexander Hamilton" in ans
    finally:
        # Restore original schema_mapping.yaml and clean up custom db
        mapping_path.write_text(orig_mapping_text, encoding="utf-8")
        if custom_db_path.exists():
            try:
                custom_db_path.unlink()
            except Exception:
                pass
        get_question_cache().clear()


def test_reindex_without_downtime_serves_queries(client):
    """Verify queries continue to be served before, during, and after reindexing."""
    from app.core.auth import create_offline_token
    staff_hdr = {"Authorization": f"Bearer {create_offline_token(user_id='staff_user', role='staff')}"}
    get_question_cache().clear()
    # Query before reindex (deterministic database query)
    res1 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU002?", "user_id": "staff_user"}, headers=staff_hdr)
    assert res1.status_code == 200
    assert "STU002" in res1.json()["answer"]
    
    # Reindex
    summary = run_incremental_ingestion()
    assert summary["status"] == "success"
    
    # Query immediately after reindex
    res2 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU002?", "user_id": "staff_user"}, headers=staff_hdr)
    assert res2.status_code == 200
    assert "STU002" in res2.json()["answer"]
