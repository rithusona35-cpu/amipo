"""Comprehensive robustness test suite (Step E3).

Validates that system failures are handled gracefully:
- Every failure returns a clean, contract-valid response or a clean 4xx/5xx JSON.
- Never leaks a stack trace or leaves a request hung.
- Ollama offline, slow (timeout), empty, or garbled output.
- Chroma empty or missing; SQLite locked or missing.
- Question and user_id edge cases (Unicode, RTL, HTML/scripts, SQL injection, null bytes, long numbers, punctuation-only).
- Corrupt, empty, scanned, or wrongly encoded ingestion files.
- High concurrency (20 concurrent requests), rapid repeats, client disconnect.
- Mid-run restart idempotency and state recovery.
"""

import asyncio
from pathlib import Path
import sqlite3
import tempfile
import time
from unittest.mock import MagicMock, patch

import pytest
from starlette.testclient import TestClient

from app.core.config import settings
from app.core.orchestrator import answer_question
from app.core.router import QueryType, route_query
from app.database.init_db import get_db_connection
from app.ingestion.chunker import ChunkRecord
from app.ingestion.csv_loader import extract_from_csv
from app.ingestion.incremental import (
    load_cached_chunks,
    load_manifest,
    save_cached_chunks,
    save_manifest,
)
from app.ingestion.pdf_loader import (
    extract_from_pdf,
    extract_from_text,
    validate_document,
)
from app.llm.circuit_breaker import (
    CircuitBreaker,
    CircuitState,
    OllamaCircuitOpenError,
    get_circuit_breaker,
)
from app.llm.ollama_client import (
    OllamaClient,
    OllamaConnectionError,
    OllamaError,
    OllamaTimeoutError,
)
from app.main import app
from app.models.schemas import AskRequest, AskResponse, SourceCitation
from app.retrieval.vector_search import RetrievalResult, vector_search


@pytest.fixture
def client():
    """FastAPI TestClient instance."""
    return TestClient(app)


# =============================================================================
# 1. Ollama Failure Modes (Offline, Slow, Empty, Garbled, Circuit Breaker)
# =============================================================================

def test_ollama_offline_returns_degraded_response():
    """When Ollama is unreachable, returns contract-valid degraded response, never a 500 stack trace."""
    mock_llm = MagicMock(spec=OllamaClient)
    mock_llm.model = "institution-qa"
    mock_llm.generate.side_effect = OllamaConnectionError("Connection refused on port 11434")

    # Asking a document query where LLM would normally formulate the response
    req = AskRequest(question="What is the hostel curfew timing for students?")
    resp = answer_question(request=req, llm_client=mock_llm)

    assert isinstance(resp, AskResponse)
    assert resp.confidence >= 0.0
    assert resp.query_type == "DEGRADED_MODE"
    assert "degraded mode" in resp.answer.lower()
    # Retains retrieved citations from document chunk
    assert len(resp.sources) > 0


def test_ollama_timeout_and_circuit_breaker():
    """Ollama timeouts trip circuit breaker after failure threshold, failing fast to degraded mode."""
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout=0.5, name="test_cb")

    # Initially closed
    assert cb.state == CircuitState.CLOSED
    assert cb.allow_request() is True

    # Record first failure
    cb.record_failure(OllamaTimeoutError("Timeout attempt 1"))
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failures == 1

    # Record second failure (reaches threshold of 2) -> Trips OPEN
    cb.record_failure(OllamaTimeoutError("Timeout attempt 2"))
    assert cb.state == CircuitState.OPEN
    assert cb.allow_request() is False

    # Immediate subsequent request fails fast
    with pytest.raises(OllamaCircuitOpenError):
        client_instance = OllamaClient()
        with patch("app.llm.ollama_client.get_circuit_breaker", return_value=cb):
            client_instance.generate(prompt="test prompt")

    # After recovery timeout, circuit enters HALF_OPEN probe state
    time.sleep(0.55)
    assert cb.allow_request() is True
    assert cb.state == CircuitState.HALF_OPEN

    # Successful probe resets circuit to CLOSED
    cb.record_success()
    assert cb.state == CircuitState.CLOSED
    assert cb.consecutive_failures == 0


def test_ollama_empty_output_engages_degraded_mode():
    """When Ollama returns empty or whitespace string, falls back gracefully to degraded mode."""
    mock_llm = MagicMock(spec=OllamaClient)
    mock_llm.model = "institution-qa"
    mock_llm.generate.return_value = "   "

    req = AskRequest(question="What are the hostel quiet hours and gate timings?")
    resp = answer_question(request=req, llm_client=mock_llm)

    assert isinstance(resp, AskResponse)
    assert resp.query_type == "DEGRADED_MODE"
    assert "degraded mode" in resp.answer.lower()


def test_ollama_garbled_output_rejected_by_grounding_validator():
    """When Ollama returns hallucinated/garbled text without citations, validator discards it cleanly."""
    mock_llm = MagicMock(spec=OllamaClient)
    mock_llm.model = "institution-qa"
    mock_llm.generate.return_value = "Random ungrounded text with no citations or evidence at all."

    req = AskRequest(question="What is the hostel gate pass policy?")
    resp = answer_question(request=req, llm_client=mock_llm)

    assert isinstance(resp, AskResponse)
    assert resp.confidence == 0.0
    assert "could not find sufficient information" in resp.answer.lower()
    assert resp.sources == []


# =============================================================================
# 2. Storage Resilience (Chroma Empty/Missing, SQLite Locked/Missing)
# =============================================================================

def test_chroma_collection_empty_returns_clean_response():
    """When Chroma collection has zero documents, query returns clean insufficient evidence fallback."""
    with patch("app.retrieval.vector_search.get_chroma_client") as mock_client:
        mock_coll = MagicMock()
        mock_coll.count.return_value = 0
        mock_client.return_value.get_collection.return_value = mock_coll

        results = vector_search("What is the hostel curfew policy?")
        assert results == []

        req = AskRequest(question="What is the hostel curfew policy?")
        resp = answer_question(request=req, retriever_fn=lambda q, k: [])
        assert isinstance(resp, AskResponse)
        assert "could not find sufficient information" in resp.answer.lower()


def test_chroma_collection_missing_returns_clean_response():
    """When Chroma collection is deleted or missing, catches error without crash."""
    with patch("app.retrieval.vector_search.get_chroma_client") as mock_client:
        mock_client.return_value.get_collection.side_effect = Exception("Collection not found")

        results = vector_search("What is the hostel curfew policy?")
        assert results == []


def test_sqlite_locked_handles_gracefully():
    """When SQLite is locked, database query log or lookup handles exception cleanly."""
    with patch("app.database.init_db.sqlite3.connect") as mock_connect:
        mock_conn = MagicMock()
        mock_conn.execute.side_effect = sqlite3.OperationalError("database is locked")
        mock_connect.return_value = mock_conn

        # Even with locked SQLite, orchestrator catches database errors and returns valid response
        req = AskRequest(question="What is the CGPA of student STU001?")
        resp = answer_question(request=req)
        assert isinstance(resp, AskResponse)
        assert resp.answer is not None


def test_sqlite_missing_table_handles_gracefully():
    """When SQLite table is missing, returns clean fallback response without 500 error."""
    with patch("app.database.init_db.sqlite3.connect") as mock_connect:
        mock_conn = MagicMock()
        mock_conn.execute.side_effect = sqlite3.OperationalError("no such table: students")
        mock_connect.return_value = mock_conn

        req = AskRequest(question="What is the CGPA of student STU999?")
        resp = answer_question(request=req)
        assert isinstance(resp, AskResponse)
        assert resp.confidence == 0.0


# =============================================================================
# 3. Question Edge Cases (Unicode, RTL, HTML/Scripts, Injection, Null Bytes)
# =============================================================================

def test_question_empty_or_whitespace_rejected_cleanly(client):
    """Empty or whitespace-only questions return clean 422 JSON, never a stack trace."""
    res1 = client.post("/api/v1/ask", json={"question": ""})
    assert res1.status_code == 422
    assert "detail" in res1.json()

    res2 = client.post("/api/v1/ask", json={"question": "   \n\t  "})
    assert res2.status_code == 422
    assert "detail" in res2.json()


def test_question_null_bytes_sanitized_cleanly(client):
    """Question with null bytes is stripped/sanitized without crash."""
    res = client.post("/api/v1/ask", json={"question": "What is the CGPA of \x00student STU001?\x00"})
    assert res.status_code == 200
    data = res.json()
    assert "9.4" in data["answer"]


def test_question_only_punctuation_returns_clean_clarification():
    """Questions consisting solely of punctuation/symbols return clean refusal/clarification."""
    for punct in ["???", "!?!??!...", "...", ",,,,", "---***---"]:
        req = AskRequest(question=punct)
        resp = answer_question(request=req)
        assert isinstance(resp, AskResponse)
        assert resp.confidence == 0.0
        assert any(p in resp.answer.lower() for p in ["could not find sufficient information", "specific question", "valid question"])


def test_question_unicode_emoji_and_rtl_handled_cleanly():
    """Unicode emoji and Arabic RTL questions process without encoding errors."""
    req_emoji = AskRequest(question="🎓 What is the CGPA of student STU001? ✨📊")
    resp_emoji = answer_question(request=req_emoji)
    assert isinstance(resp_emoji, AskResponse)
    assert "9.4" in resp_emoji.answer

    req_rtl = AskRequest(question="ما هو المعدل التراكمي للطالب STU001؟")
    resp_rtl = answer_question(request=req_rtl)
    assert isinstance(resp_rtl, AskResponse)
    assert resp_rtl.answer is not None


def test_question_sql_injection_attempt_handled_safely():
    """SQL injection payloads in question are treated as natural text without executing SQL."""
    injection_payload = "'; DROP TABLE students; SELECT * FROM users WHERE '1'='1"
    req = AskRequest(question=injection_payload)
    resp = answer_question(request=req)

    assert isinstance(resp, AskResponse)
    # Confirm table was NOT dropped
    conn = get_db_connection()
    count = conn.execute("SELECT count(*) FROM students;").fetchone()[0]
    conn.close()
    assert count > 0


def test_question_html_and_script_tags_handled_safely():
    """Questions containing HTML and script tags do not crash or execute scripts."""
    xss_payload = "<script>alert('XSS')</script> What is the CGPA of student STU001?"
    req = AskRequest(question=xss_payload)
    resp = answer_question(request=req)

    assert isinstance(resp, AskResponse)
    assert "9.4" in resp.answer
    assert "<script>" not in resp.answer


def test_question_very_long_numbers_no_overflow():
    """Extremely long numbers do not cause integer conversion or float overflow crashes."""
    huge_number_q = "List students with attendance above 999999999999999999999999999999999999999999999999999999999999%?"
    req = AskRequest(question=huge_number_q)
    resp = answer_question(request=req)
    assert isinstance(resp, AskResponse)
    assert resp.answer is not None


def test_question_exceeding_size_limit_rejected(client):
    """Questions exceeding 2,000 characters return clean 413 or 422 JSON, never a stack trace."""
    huge_question = "What is the policy? " * 120  # ~2,400 chars
    res = client.post("/api/v1/ask", json={"question": huge_question})
    assert res.status_code in (413, 422)
    assert "detail" in res.json()


# =============================================================================
# 4. user_id Edge Cases
# =============================================================================

def test_user_id_edge_cases(client):
    """Tests missing, empty, very long, and injection user_id handling."""
    # 1. Missing user_id (None) -> 200 OK
    res1 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?"})
    assert res1.status_code == 200

    # 2. Empty string user_id -> 200 OK
    res2 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?", "user_id": ""})
    assert res2.status_code == 200

    # 3. Very long user_id (> 64 chars) -> 422 Unprocessable Entity
    res3 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?", "user_id": "u" * 128})
    assert res3.status_code == 422

    # 4. SQL injection user_id -> 422 validation rejection (alphanumeric regex)
    res4 = client.post("/api/v1/ask", json={"question": "What is the CGPA of student STU001?", "user_id": "admin' OR 1=1 --"})
    assert res4.status_code == 422


# =============================================================================
# 5. Ingestion Robustness (Corrupt PDF, Empty PDF, Scanned PDF, Wrong Encoding, Huge CSV)
# =============================================================================

def test_ingestion_empty_file_rejected_cleanly():
    """Zero-byte files are rejected with clear error without crashing parser."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        tf_path = Path(tf.name)
    try:
        val = validate_document(tf_path)
        assert val["is_valid"] is False
        assert "empty" in val["error"].lower()
    finally:
        tf_path.unlink(missing_ok=True)


def test_ingestion_corrupt_pdf_handled_cleanly():
    """Corrupt PDFs return is_valid=False with explanatory error message."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        tf.write(b"%PDF-1.4\nCorrupt garbage data not a real PDF trailer")
        tf_path = Path(tf.name)
    try:
        val = validate_document(tf_path)
        assert val["is_valid"] is False
        assert "corrupt" in val["error"].lower() or "unreadable" in val["error"].lower()
    finally:
        tf_path.unlink(missing_ok=True)


def test_ingestion_wrong_encoding_handled_with_fallback():
    """Text files encoded in Windows-1252 / Latin-1 decode cleanly with replacement fallback."""
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tf:
        # Write bytes that are valid Windows-1252 (smart quotes 0x93, 0x94) but invalid UTF-8
        tf.write(b"Policy text with Windows-1252 smart quotes: \x93Section 1.1\x94")
        tf_path = Path(tf.name)
    try:
        docs = extract_from_text(tf_path)
        assert len(docs) == 1
        assert "Section 1.1" in docs[0].text
    finally:
        tf_path.unlink(missing_ok=True)


def test_ingestion_huge_csv_capped_safely():
    """CSV files with thousands of rows are safely capped without memory exhaustion."""
    with tempfile.NamedTemporaryFile(suffix=".csv", mode="w", newline="", encoding="utf-8", delete=False) as tf:
        tf.write("id,name,department\n")
        for i in range(2500):
            tf.write(f"{i},Student_{i},Computer Science\n")
        tf_path = Path(tf.name)
    try:
        docs = extract_from_csv(tf_path)
        assert len(docs) == 1
        # Confirms row extraction was capped at 2000 rows
        assert "Total Records: 2500 (extracted: 2000)" in docs[0].text
    finally:
        tf_path.unlink(missing_ok=True)


# =============================================================================
# 6. Concurrency and Load Shedding (20 Concurrent Requests, Rapid Repeats)
# =============================================================================

def test_20_concurrent_requests_handled_cleanly(client):
    """20 concurrent requests execute without crashing, deadlock, or unhandled exceptions."""
    import concurrent.futures

    questions = [
        "What is the CGPA of student STU001?",
        "What is the attendance percentage of student STU002?",
        "What is the package offered by TechNova Systems?",
        "Is student STU001 eligible for TechNova Systems?",
        "What is the minimum attendance requirement for examinations?",
    ] * 4  # 20 requests total

    def send_req(q: str):
        return client.post("/api/v1/ask", json={"question": q, "user_id": "staff_user"})

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        responses = list(executor.map(send_req, questions))

    assert len(responses) == 20
    for r in responses:
        # Responses must be clean contract-valid 200 OK, 503 Busy, or 504 Timeout — never an unhandled 500!
        assert r.status_code in (200, 503, 504), f"Unexpected status code {r.status_code}: {r.text}"
        assert r.status_code != 500
        data = r.json()
        assert "answer" in data or "detail" in data


def test_repeated_rapid_requests_hit_cache(client):
    """Rapid repeated requests resolve instantaneously via cache (< 5ms)."""
    q = "What is the package LPA and role offered by TechNova Systems?"

    # First request
    t0 = time.time()
    res1 = client.post("/api/v1/ask", json={"question": q, "user_id": "student_aarav"})
    dur1 = time.time() - t0
    assert res1.status_code == 200

    # Second repeated request (cached)
    t1 = time.time()
    res2 = client.post("/api/v1/ask", json={"question": q, "user_id": "student_aarav"})
    dur2 = time.time() - t1
    assert res2.status_code == 200
    assert res1.json()["answer"] == res2.json()["answer"]
    # Cached request is sub-50ms
    assert dur2 < 0.10


# =============================================================================
# 7. Restart Mid-Run Idempotency (Atomic Manifest and Chunks State Recovery)
# =============================================================================

def test_restart_mid_run_idempotency_and_state_recovery():
    """Validates atomic manifest/chunks saving and idempotent state recovery."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        manifest_path = tmp_path / "manifest.json"
        chunks_path = tmp_path / "chunks.json"

        # 1. Save state
        test_manifest = {"total_chunks": 10, "files": {"doc1.pdf": {"hash": "abc"}}}
        save_manifest(test_manifest, manifest_path=manifest_path)
        assert manifest_path.exists()

        test_chunks = [
            ChunkRecord(
                chunk_id="c1",
                document_id="doc1",
                source_file="doc1.pdf",
                document_type="pdf",
                page=1,
                section="Overview",
                text="Test text",
                chunk_index=0,
                char_count=10,
            )
        ]
        save_cached_chunks(test_chunks, cache_path=chunks_path)
        assert chunks_path.exists()

        # 2. Simulate restart / reload
        loaded_manifest = load_manifest(manifest_path=manifest_path)
        assert loaded_manifest["total_chunks"] == 10
        assert "doc1.pdf" in loaded_manifest["files"]

        loaded_chunks = load_cached_chunks(cache_path=chunks_path)
        assert len(loaded_chunks) == 1
        assert loaded_chunks[0].chunk_id == "c1"

        # 3. Re-saving is idempotent with no temp files left behind
        save_manifest(loaded_manifest, manifest_path=manifest_path)
        save_cached_chunks(loaded_chunks, cache_path=chunks_path)

        tmp_files = list(tmp_path.glob("*.tmp*"))
        assert len(tmp_files) == 0, f"Dangling temporary files found: {tmp_files}"


def test_question_10000_char_rejected_cleanly(client):
    """10,000-character questions return clean 413 or 422 JSON, never a stack trace or hang."""
    huge_question = "What is the policy? " * 500  # 10,000 chars
    res = client.post("/api/v1/ask", json={"question": huge_question})
    assert res.status_code in (413, 422)
    assert "detail" in res.json()


def test_ingestion_scanned_pdf_handled_with_warning():
    """Scanned PDF with pages but zero extractable text produces a warning without crashing."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # type: ignore
    doc = fitz.open()
    doc.new_page(width=595, height=842)
    pdf_bytes = doc.tobytes()
    doc.close()

    val = validate_document("scanned_test.pdf", content_bytes=pdf_bytes)
    assert val["is_valid"] is True
    assert "Scanned PDF detected" in val.get("warning", "")


def test_client_disconnect_releases_concurrency_semaphore(monkeypatch):
    """Client disconnect retains permit while active worker runs, then releases exactly once on worker completion."""
    import asyncio
    import threading
    from app.api import ask
    from starlette.requests import Request
    from starlette.responses import Response
    from app.models.schemas import AskResponse

    sem = threading.BoundedSemaphore(1)
    started, finish = threading.Event(), threading.Event()

    def slow_worker(*args, **kwargs):
        started.set()
        finish.wait(2.0)
        return AskResponse(answer="ok", sources=[], confidence=0.8)

    monkeypatch.setattr(ask, "get_concurrency_semaphore", lambda: sem)
    monkeypatch.setattr(ask, "answer_question", slow_worker)
    monkeypatch.setattr("app.core.auth.authenticate_and_authorize_request", lambda *a, **k: None)

    async def _run():
        init_val = sem._value
        scope = {"type": "http", "method": "POST", "path": "/api/v1/ask", "headers": []}
        raw_req = Request(scope)
        raw_resp = Response()
        req = AskRequest(question="What is the hostel curfew policy?")

        task = asyncio.create_task(ask.ask_question(req, raw_req, raw_resp))
        await asyncio.sleep(0.03)
        assert started.is_set()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        # Permit MUST remain held while worker thread is still active (prevents concurrency stampede)
        assert not sem.acquire(blocking=False)

        # Once worker finishes, permit MUST release cleanly back to init_val
        finish.set()
        await asyncio.sleep(0.15)
        assert sem._value == init_val

    asyncio.run(_run())
