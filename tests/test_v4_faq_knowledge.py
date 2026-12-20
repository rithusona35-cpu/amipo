"""Targeted compliance tests for the privacy-safe Verified FAQ Knowledge Layer (PS7).

Covers 22 scenarios: repeated questions, paraphrases, outdated policy invalidation,
data_version staleness, private-query exclusion, PII scrubbing, authorization,
unsupported/low-confidence rejection, missing citations, and non-authoritative contract.
"""

import json
import sqlite3
from pathlib import Path

import pytest

from app.core.faq_knowledge import (
    find_verified_faq_candidates,
    is_public_safe_question,
    validate_faq_row,
)
from app.ingestion.incremental import _replace_directory_contents


@pytest.fixture()
def isolated_faq_env(tmp_path):
    db_path = tmp_path / "faq_test.db"
    proc_dir = tmp_path / "processed"
    proc_dir.mkdir(parents=True)

    chunks = [
        {
            "chunk_id": "attendance_policy_2026_p1_c1",
            "document_id": "attendance_policy_2026",
            "effective_date": "2026-08-01",
            "version": "2.0",
            "supersedes": "attendance_policy_2024",
            "text": "Minimum attendance is 70% effective Autumn 2026.",
        },
        {
            "chunk_id": "attendance_policy_2024_p1_c1",
            "document_id": "attendance_policy_2024",
            "effective_date": "2024-06-01",
            "version": "1.0",
            "supersedes": "",
            "text": "Legacy attendance requirement was 75%.",
        },
        {
            "chunk_id": "fee_structure_2026_p1_c2",
            "document_id": "fee_structure_2026",
            "effective_date": "2026-07-01",
            "version": "1.0",
            "supersedes": "",
            "text": "Regular semester examination fee is INR 1,200.",
        },
        {
            "chunk_id": "hostel_policy_p1_c1",
            "document_id": "hostel_policy",
            "effective_date": "2025-01-01",
            "version": "1.0",
            "supersedes": "",
            "text": "Weekday hostel curfew timing is 21:30.",
        },
    ]
    (proc_dir / "chunks.json").write_text(json.dumps(chunks), encoding="utf-8")
    (proc_dir / "data_version.txt").write_text("100", encoding="utf-8")

    con = sqlite3.connect(str(db_path))
    with con:
        con.execute(
            """
            CREATE TABLE query_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT, request_id TEXT, question TEXT, query_type TEXT,
                sql_executed TEXT, retrieved_doc_ids TEXT, answer TEXT,
                confidence REAL, user_id TEXT, role TEXT, access_status TEXT,
                effective_question TEXT
            );
            """
        )
        seed_rows = [
            # Valid public FAQ rows
            ("What is the minimum attendance required in 2026?", "DOCUMENT_QUERY", '["attendance_policy_2026_p1_c1"]', "70% minimum attendance.", 0.88, None, "guest", "allowed"),
            ("What is the regular semester examination fee?", "DOCUMENT_QUERY", '["fee_structure_2026_p1_c2"]', "INR 1,200.", 0.85, None, "guest", "allowed"),
            ("What is the weekday hostel curfew timing?", "DOCUMENT_QUERY", '["hostel_policy_p1_c1"]', "21:30.", 0.82, None, "guest", "allowed"),
            # Duplicate repeated question (deduped)
            ("What is the minimum attendance required in 2026?", "DOCUMENT_QUERY", '["attendance_policy_2026_p1_c1"]', "70% minimum attendance.", 0.90, None, "guest", "allowed"),
            # Superseded policy row (must be rejected)
            ("What was the 2024 attendance policy?", "DOCUMENT_QUERY", '["attendance_policy_2024_p1_c1"]', "75%.", 0.86, None, "guest", "allowed"),
            # Deleted/missing chunk row (must be rejected)
            ("What is the old lab safety fee?", "DOCUMENT_QUERY", '["deleted_chunk_p1_c9"]', "INR 500.", 0.91, None, "guest", "allowed"),
            # Private student / staff rows (must be excluded)
            ("What is my CGPA?", "DOCUMENT_QUERY", '["attendance_policy_2026_p1_c1"]', "9.4", 0.95, "student_aarav", "student", "allowed"),
            ("What is STU001 attendance percentage?", "DOCUMENT_QUERY", '["attendance_policy_2026_p1_c1"]', "92.5%", 0.95, None, "guest", "allowed"),
            ("List staff salary report for faculty", "DOCUMENT_QUERY", '["attendance_policy_2026_p1_c1"]', "Confidential", 0.90, "staff_user", "staff", "allowed"),
            # PII email/phone (must be excluded)
            ("What is contact info for aarav@institution.edu?", "DOCUMENT_QUERY", '["hostel_policy_p1_c1"]', "Hidden", 0.90, None, "guest", "allowed"),
            ("Lookup student phone 9876543210 details", "DOCUMENT_QUERY", '["hostel_policy_p1_c1"]', "Hidden", 0.90, None, "guest", "allowed"),
            # Low confidence / refusal / unsupported / DB routes (must be excluded)
            ("What is the cafeteria pizza menu?", "DOCUMENT_QUERY", '["hostel_policy_p1_c1"]', "Unknown", 0.40, None, "guest", "allowed"),
            ("What is the capital of France?", "UNSUPPORTED_QUERY", '[]', "I could not find sufficient information.", 0.0, None, "guest", "allowed"),
            ("How many students are in CSE?", "DATABASE_QUERY", '["agg:students"]', "16", 0.98, None, "guest", "allowed"),
            ("What is the minimum attendance?", "DOCUMENT_QUERY", '["attendance_policy_2026_p1_c1"]', "Access Denied", 0.85, None, "guest", "denied"),
            ("What is the attendance rule?", "DOCUMENT_QUERY", '[]', "70%", 0.85, None, "guest", "allowed"),
        ]
        for q, qt, docs, ans, conf, uid, role, acc in seed_rows:
            con.execute(
                "INSERT INTO query_log (timestamp,request_id,question,query_type,sql_executed,retrieved_doc_ids,answer,confidence,user_id,role,access_status,effective_question) VALUES ('2026-12-01','req',?,?, '', ?, ?, ?, ?, ?, ?, ?);",
                (q, qt, docs, ans, conf, uid, role, acc, q),
            )
    con.close()
    return db_path, proc_dir


@pytest.mark.parametrize("bad_q", [
    "What is my CGPA?",
    "What is my attendance in CS301?",
    "Am I eligible for TechNova?",
    "Show STU001 grades",
    "Show ZNT2026_001 record",
    "Get Aadhaar number for students",
    "Give email user@institution.edu",
    "Find phone 9876543210",
    "Show password hash",
    "hi",
])
def test_private_and_pii_questions_rejected(bad_q):
    assert is_public_safe_question(bad_q) is False


def test_exact_public_question_returns_revalidated_non_authoritative_candidate(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    res = find_verified_faq_candidates("What is the minimum attendance required in 2026?", db_path=db_path, processed_dir=proc_dir)
    assert len(res) == 1  # deduplicated
    assert res[0].revalidated is True
    assert res[0].is_authoritative is False
    assert res[0].cited_doc_ids == ["attendance_policy_2026_p1_c1"]
    assert res[0].effective_dates["attendance_policy_2026_p1_c1"] == "2026-08-01"


def test_paraphrased_repeated_question_matches(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    res = find_verified_faq_candidates("minimum attendance required 2026", db_path=db_path, processed_dir=proc_dir)
    assert res and "2026" in res[0].question


def test_fee_paraphrase_matches_fee_chunk(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    res = find_verified_faq_candidates("regular semester examination fee", db_path=db_path, processed_dir=proc_dir)
    assert res and "fee_structure_2026_p1_c2" in res[0].cited_doc_ids


def test_curfew_paraphrase_matches_hostel_chunk(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    res = find_verified_faq_candidates("weekday hostel curfew timing", db_path=db_path, processed_dir=proc_dir)
    assert res and "hostel_policy_p1_c1" in res[0].cited_doc_ids


def test_superseded_policy_chunk_rejected(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    res = find_verified_faq_candidates("What was the 2024 attendance policy?", db_path=db_path, processed_dir=proc_dir)
    assert all("attendance_policy_2024_p1_c1" not in e.cited_doc_ids for e in res)


def test_deleted_missing_chunk_rejected(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    res = find_verified_faq_candidates("What is the old lab safety fee?", db_path=db_path, processed_dir=proc_dir)
    assert res == []


def test_data_version_mismatch_invalidates_stale_faq(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    res = find_verified_faq_candidates(
        "What is the minimum attendance required in 2026?",
        db_path=db_path,
        processed_dir=proc_dir,
        expected_data_version="99",
    )
    assert res == []


def test_private_user_queries_never_returned_to_guest(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    assert find_verified_faq_candidates("What is STU001 attendance percentage?", db_path=db_path, processed_dir=proc_dir) == []
    assert find_verified_faq_candidates("List staff salary report for faculty", db_path=db_path, processed_dir=proc_dir) == []


def test_unsupported_and_low_confidence_queries_excluded(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    assert find_verified_faq_candidates("What is the capital of France?", db_path=db_path, processed_dir=proc_dir) == []
    assert find_verified_faq_candidates("What is the cafeteria pizza menu?", db_path=db_path, processed_dir=proc_dir) == []


def test_missing_citations_and_denied_rows_excluded(isolated_faq_env):
    chunks = {"c1": {"chunk_id": "c1", "document_id": "d1", "text": "ok"}}
    ok1, reason1, _ = validate_faq_row(
        {"role": "guest", "access_status": "allowed", "query_type": "DOCUMENT_QUERY", "question": "What is the exam fee?", "answer": "INR 1200", "confidence": 0.9, "retrieved_doc_ids": "[]"},
        chunks, "100",
    )
    assert not ok1 and reason1 == "missing_citations"
    ok2, reason2, _ = validate_faq_row(
        {"role": "guest", "access_status": "denied", "query_type": "DOCUMENT_QUERY", "question": "What is the exam fee?", "answer": "Access Denied", "confidence": 0.9, "retrieved_doc_ids": '["c1"]'},
        chunks, "100",
    )
    assert not ok2 and reason2 == "access_status_not_allowed"


def test_data_version_bump_invalidates_purged_chunk(isolated_faq_env):
    db_path, proc_dir = isolated_faq_env
    assert len(find_verified_faq_candidates("What is the weekday hostel curfew timing?", db_path=db_path, processed_dir=proc_dir)) == 1
    (proc_dir / "chunks.json").write_text("[]", encoding="utf-8")
    assert find_verified_faq_candidates("What is the weekday hostel curfew timing?", db_path=db_path, processed_dir=proc_dir) == []


def test_replace_directory_contents_preserves_root_dir_like_docker_mount(tmp_path):
    src = tmp_path / "stage"
    dst = tmp_path / "mount_root"
    (src / "sub").mkdir(parents=True)
    (src / "chroma.sqlite3").write_text("new-db", encoding="utf-8")
    (src / "sub" / "idx.bin").write_text("new-idx", encoding="utf-8")
    dst.mkdir()
    dst_inode = dst.stat().st_ino
    (dst / "stale.txt").write_text("old", encoding="utf-8")

    _replace_directory_contents(src, dst)
    assert dst.exists() and dst.stat().st_ino == dst_inode  # root dir never deleted
    assert not (dst / "stale.txt").exists()
    assert (dst / "chroma.sqlite3").read_text(encoding="utf-8") == "new-db"
    assert (dst / "sub" / "idx.bin").read_text(encoding="utf-8") == "new-idx"
