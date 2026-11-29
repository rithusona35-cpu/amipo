"""Pytest configuration and session fixtures for institutional QA test suite."""

import os
import re
import sys
import pytest

os.environ.setdefault("APP_ENV", "test")

from app.llm.ollama_client import OllamaClient

try:
    import pymupdf  # noqa: F401
except ImportError:
    try:
        import fitz  # type: ignore
        sys.modules["pymupdf"] = fitz
    except ImportError:
        pass


def pytest_configure(config):
    """Register custom markers and ensure database views exist."""
    config.addinivalue_line(
        "markers",
        "slow: marks tests as slow real-model integration tests (one per institutional behaviour)"
    )
    try:
        from app.database.views import ensure_canonical_views
        ensure_canonical_views()
    except Exception:
        pass


@pytest.fixture(scope="session", autouse=True)
def shared_session_embedder():
    """Pre-load SentenceTransformer embedder once per session to eliminate per-test overhead."""
    from app.ingestion.embed_and_store import get_embedding_model
    return get_embedding_model()


def _synthesize_grounded_mock_draft(prompt: str) -> str:
    """Deterministic, zero-latency grounded mock draft answering from retrieved evidence."""
    # 1. Document evidence chunks
    chunk_pattern = re.compile(
        r"Evidence ID:\s*\[([^\]]+)\]\s*\n(?:[^\n]*\n)?Content:\s*(.*?)(?=\nEvidence ID:|\n=== RESPONSE|\Z)",
        re.DOTALL,
    )
    chunks = chunk_pattern.findall(prompt)
    if not chunks:
        # Check database records
        db_pattern = re.compile(
            r"Evidence ID:\s*\[([^\]]+)\]\s*\nData:\s*(.*?)(?=\nEvidence ID:|\n=== RESPONSE|\Z)",
            re.DOTALL,
        )
        db_chunks = db_pattern.findall(prompt)
        if db_chunks:
            rec_id, data_text = db_chunks[0]
            return f"According to institutional database records, {data_text.strip()} [{rec_id}]."
        return "I could not find sufficient information in the available institutional data."

    q_match = re.search(r"=== QUESTION ===\s*\n(.*?)\n===", prompt, re.DOTALL)
    question = q_match.group(1).strip() if q_match else ""

    candidates = []
    needs_num = bool(re.search(r"\bhow many\b", question.lower()))
    scan_limit = len(chunks) if needs_num else 2
    q_words = set(re.findall(r"\b\w{3,}\b", question.lower())) - {
        "what", "when", "where", "which", "who", "why", "how", "does", "have", "with",
        "from", "that", "this", "policy", "regulations", "institutional"
    }

    for idx, (rec_id, text) in enumerate(chunks[:scan_limit]):
        text_clean = text.strip()
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text_clean) if len(s.strip()) > 15]
        if not sentences:
            sentences = [text_clean[:200]]

        best_sentence = sentences[0]
        best_score = -1
        for sent in sentences:
            if sent.endswith("?") or re.match(r"^Q\d*[:.]", sent, re.IGNORECASE):
                continue
            s_words = set(re.findall(r"\b\w{3,}\b", sent.lower()))
            overlap = len(q_words & s_words)
            if needs_num and re.search(r"\d", sent) and overlap >= 1:
                overlap += 2
            if overlap > best_score:
                best_score = overlap
                best_sentence = sent

        if best_sentence.endswith("?") or re.match(r"^Q\d*[:.]", best_sentence, re.IGNORECASE):
            for sent in sentences:
                if not (sent.endswith("?") or re.match(r"^Q\d*[:.]", sent, re.IGNORECASE)):
                    best_sentence = sent
                    break

        if not best_sentence.endswith((".", "!", "?")):
            best_sentence += "."

        has_digit = bool(re.search(r"\d", best_sentence))
        candidates.append((best_score, -idx, f"{best_sentence} [{rec_id}]", has_digit))
        if not needs_num and best_score >= 2:
            break

    if needs_num:
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    else:
        candidates = candidates[:2]

    selected = [c[2] for c in candidates[:2]]
    return " ".join(selected)


@pytest.fixture(autouse=True)
def mock_llm_for_logic_tests(request, monkeypatch):
    """Mocks the LLM for logic tests to achieve sub-minute execution, while keeping real LLM calls for slow tests."""
    if (
        request.node.get_closest_marker("slow") is not None
        or request.node.get_closest_marker("no_mock_llm") is not None
        or "ollama" in request.node.fspath.basename
        or "test_ollama" in request.node.name
    ):
        if request.node.get_closest_marker("slow") is not None:
            # Check if Ollama daemon is reachable; if not, skip gracefully in headless/CI environments
            try:
                import urllib.request
                req = urllib.request.Request("http://127.0.0.1:11434/api/tags", method="GET")
                with urllib.request.urlopen(req, timeout=1.0) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                pass
            pytest.skip("Ollama daemon is not reachable on http://127.0.0.1:11434 (skipped in headless/CI environments)")
        return

    orig_generate = OllamaClient.generate

    def mocked_generate(self, prompt, system=None, temperature=0.0, options=None, model=None):
        if system == "You are an expert SQL assistant." or "DEV EXAMPLES:" in prompt or "Query ONLY from the provided canonical views" in prompt:
            # Fallback SQL mock
            if "v_attendance" in prompt:
                return "SELECT student_id, course_id, attendance_percentage FROM v_attendance LIMIT 50;"
            elif "v_students" in prompt:
                return "SELECT student_id, name, department, cgpa FROM v_students LIMIT 50;"
            elif "v_companies" in prompt:
                return "SELECT company_name, package_lpa, min_cgpa FROM v_companies LIMIT 50;"
            return "SELECT * FROM v_students LIMIT 50;"
        return _synthesize_grounded_mock_draft(prompt)

    monkeypatch.setattr(OllamaClient, "generate", mocked_generate)
