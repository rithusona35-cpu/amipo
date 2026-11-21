"""Regression tests for pre-production hardening, exception shielding, and resilience."""

from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from app.core.orchestrator import answer_question
from app.ingestion.pdf_loader import (
    extract_from_pdf,
    extract_from_text,
    load_document,
    load_documents_from_dir,
)
from app.llm.circuit_breaker import OllamaCircuitOpenError
from app.llm.ollama_client import OllamaClient, OllamaConnectionError, OllamaTimeoutError
from app.models.schemas import AskRequest


def test_orchestrator_handles_sql_executor_exception_gracefully():
    """Verifies orchestrator does not crash when the SQL execution layer raises an unhandled exception."""
    failing_sql_executor = MagicMock(side_effect=RuntimeError("Simulated database connection reset"))

    req = AskRequest(question="What is the CGPA of STU001?", user_id="TEST_SQL_FAIL")
    # Should catch exception and return fallback without crashing
    res = answer_question(req, sql_executor_fn=failing_sql_executor)

    assert res.answer is not None
    assert res.confidence == 0.0
    assert len(res.sources) == 0


def test_orchestrator_handles_retriever_exception_gracefully():
    """Verifies orchestrator does not crash when the document retrieval layer raises an unhandled exception."""
    failing_retriever = MagicMock(side_effect=OSError("ChromaDB index locked"))

    req = AskRequest(
        question="What is the minimum attendance requirement to write end-semester exams according to regulations?",
        user_id="TEST_RET_FAIL",
    )
    res = answer_question(req, retriever_fn=failing_retriever)

    assert res.answer is not None
    assert res.confidence == 0.0


def test_orchestrator_handles_llm_crash_gracefully():
    """Verifies orchestrator catches LLM failure and returns graceful service-unavailable response."""
    from app.core.cache import get_question_cache
    get_question_cache().clear()
    failing_llm = MagicMock()
    failing_llm.generate.side_effect = OllamaConnectionError("Cannot reach Ollama at localhost:11434")
    failing_llm.model = "phi3:mini"

    # Use a document query so that LLM inference is invoked
    req = AskRequest(question="What is the minimum attendance requirement for exams?", user_id="staff_user")
    res = answer_question(req, llm_client=failing_llm)

    assert "service is currently unavailable" in res.answer or "sufficient" in res.answer or "Degraded Mode" in res.answer
    assert res.confidence <= 0.60


def test_ollama_client_unreachable_raises_typed_connection_error():
    """Verifies OllamaClient raises OllamaConnectionError when connection is refused."""
    import httpx
    from app.llm.circuit_breaker import get_circuit_breaker
    get_circuit_breaker().reset()
    client = OllamaClient(base_url="http://127.0.0.1:59999", timeout=1)
    with patch("httpx.Client.get", side_effect=httpx.ConnectError("Connection refused")):
        assert not client.is_available()
        assert not client.is_healthy()

    with patch("httpx.Client.post", side_effect=httpx.ConnectError("Connection refused")):
        with pytest.raises((OllamaConnectionError, OllamaCircuitOpenError)):
            client.generate(prompt="Hello", system="You are an assistant.")
    get_circuit_breaker().reset()


def test_ollama_client_timeout_retry_behavior():
    """Verifies OllamaClient retries on timeout and raises OllamaTimeoutError on persistent timeout."""
    import httpx
    from app.llm.circuit_breaker import get_circuit_breaker
    get_circuit_breaker().reset()
    client = OllamaClient(base_url="http://127.0.0.1:11434", timeout=1)

    with patch("httpx.Client.post", side_effect=httpx.TimeoutException("Read timed out")):
        with pytest.raises((OllamaTimeoutError, OllamaCircuitOpenError)):
            client.generate(prompt="Hello", system="You are an assistant.")
    get_circuit_breaker().reset()


def test_ollama_client_bad_http_status():
    """Verifies OllamaClient raises OllamaError on 500 status from Ollama daemon."""
    from app.llm.circuit_breaker import OllamaError, get_circuit_breaker
    get_circuit_breaker().reset()
    client = OllamaClient(base_url="http://127.0.0.1:11434", timeout=1)

    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_resp.text = "Internal Model Error"

    with patch("httpx.Client.post", return_value=mock_resp):
        with pytest.raises(OllamaError):
            client.generate(prompt="Hello", system="You are an assistant.")


def test_pdf_loader_handles_nonexistent_or_invalid_file():
    """Verifies pdf_loader raises or handles missing files cleanly without unhandled crashes."""
    non_existent = Path("data/documents/does_not_exist_12345.pdf")
    with pytest.raises(FileNotFoundError):
        extract_from_pdf(non_existent)


def test_load_documents_from_dir_skips_nonexistent_dir(tmp_path):
    """Verifies load_documents_from_dir returns empty list when directory is empty."""
    empty_dir = tmp_path / "empty_docs"
    empty_dir.mkdir()
    docs = load_documents_from_dir(empty_dir)
    assert docs == []


def test_load_document_unsupported_format(tmp_path):
    """Verifies load_document skips unsupported file formats gracefully."""
    dummy_file = tmp_path / "test.bin"
    dummy_file.write_bytes(b"\x00\x01\x02")
    docs = load_document(dummy_file)
    assert docs == []
