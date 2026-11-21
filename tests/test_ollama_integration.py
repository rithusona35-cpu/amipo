"""Comprehensive audit and integration tests for local Ollama integration and grounding.

Tested Scenarios:
1. Valid document question (DOCUMENT_QUERY) with evidence bundle & grounded citation.
2. Valid database question (DATABASE_QUERY) with parameterized SQL evidence.
3. Hybrid question (HYBRID_QUERY) synthesizing both SQL snippets and document policy.
4. Missing evidence returns standard fallback response ("I could not find sufficient...").
5. Irrelevant question (UNSUPPORTED_QUERY) short-circuits before LLM.
6. Ollama unavailable (OllamaConnectionError) engages degraded mode gracefully.
7. Malformed model response (empty, whitespace, error string, fake citation) handles cleanly.
8. Strict offline security: rejects non-local hostnames.
9. Hardware & RAM constraint verification: preserves 8GB total RAM limit.
"""

from unittest.mock import MagicMock, patch
import pytest

from app.core.cache import get_question_cache
from app.core.config import settings
from app.core.hardware import get_active_hardware_profile, load_hardware_profiles
from app.core.orchestrator import answer_question
from app.llm.circuit_breaker import get_circuit_breaker
from app.llm.ollama_client import (
    OllamaClient,
    OllamaConnectionError,
    OllamaError,
    OllamaTimeoutError,
)
from app.llm.prompts import (
    STANDARD_INSUFFICIENT_EVIDENCE_MSG,
    SYSTEM_PROMPT,
    build_user_prompt,
)
from app.models.schemas import AskRequest


pytestmark = pytest.mark.no_mock_llm


@pytest.fixture(autouse=True)
def clean_environment():
    """Ensures each test operates with a fresh question cache and circuit breaker."""
    get_question_cache().clear()
    cb = get_circuit_breaker()
    cb.reset()
    yield
    get_question_cache().clear()
    cb.reset()


@pytest.fixture
def mock_llm():
    """Provides a mocked OllamaClient for controlled inference testing."""
    mock = MagicMock(spec=OllamaClient)
    mock.model = settings.llm_model
    mock.timeout = 30
    return mock


# --------------------------------------------------------------------------
# Test 1: Valid Document Question
# --------------------------------------------------------------------------
def test_valid_document_question(mock_llm):
    """Verifies DOCUMENT_QUERY gathers retrieved chunks, builds user prompt with evidence, and returns cited answer."""
    captured_prompts = []

    def mock_generate(prompt: str, system: str = "", **kwargs) -> str:
        captured_prompts.append(prompt)
        import re
        record_ids = re.findall(r"Evidence ID: \[([^\]]+)\]", prompt)
        assert len(record_ids) > 0, "No document evidence IDs found in prompt!"
        target_id = record_ids[0]
        return f"Under institutional academic regulations, students must maintain at least 75% attendance to write end-semester examinations [{target_id}]."

    mock_llm.generate.side_effect = mock_generate

    req = AskRequest(
        question="What is the minimum attendance requirement to write end-semester examinations?",
        user_id="staff_user",
    )
    res = answer_question(req, llm_client=mock_llm)

    assert mock_llm.generate.call_count == 1
    assert "75% attendance" in res.answer
    assert len(res.sources) >= 1
    assert res.confidence >= 0.40
    assert res.query_type == "DOCUMENT_QUERY"

    # Verify prompt evidence formatting
    assert len(captured_prompts) == 1
    assert "=== QUESTION ===" in captured_prompts[0]
    assert "=== EVIDENCE BUNDLE ===" in captured_prompts[0]
    assert "--- RETRIEVED DOCUMENT EVIDENCE ---" in captured_prompts[0]
    assert "Evidence ID: [" in captured_prompts[0]


# --------------------------------------------------------------------------
# Test 2: Valid Database Question
# --------------------------------------------------------------------------
def test_valid_database_question(mock_llm):
    """Verifies DATABASE_QUERY uses parameterized SQL templates and returns deterministic grounded answer."""
    req = AskRequest(
        question="What is the CGPA of student STU001?",
        user_id="staff_user",
    )
    res = answer_question(req, llm_client=mock_llm)

    # In deterministic mode, direct database questions bypass LLM inference
    assert mock_llm.generate.call_count == 0
    assert "9.4" in res.answer
    assert "Aarav Sharma" in res.answer or "STU001" in res.answer
    assert any("students:STU001" in s.record_id for s in res.sources)
    assert res.confidence >= 0.50
    assert res.query_type == "DATABASE_QUERY"


# --------------------------------------------------------------------------
# Test 3: Hybrid Question
# --------------------------------------------------------------------------
def test_valid_hybrid_question(mock_llm):
    """Verifies HYBRID_QUERY provides both database records and document policy chunks in evidence bundle."""
    captured_prompts = []

    def mock_generate(prompt: str, system: str = "", **kwargs) -> str:
        captured_prompts.append(prompt)
        import re
        record_ids = re.findall(r"Evidence ID: \[([^\]]+)\]", prompt)
        doc_ids = [r for r in record_ids if "policy" in r or "attendance_policy" in r]
        sql_ids = [r for r in record_ids if "attendance:" in r or "students:" in r or ("STU005" in r and r not in doc_ids)]

        doc_ref = doc_ids[0] if doc_ids else record_ids[0]
        sql_ref = sql_ids[0] if sql_ids else (record_ids[1] if len(record_ids) > 1 else record_ids[0])

        return (
            f"Student STU005 has an attendance of 65.0% [{sql_ref}], which allows medical condonation "
            f"between 65% and 75% under institutional regulations [{doc_ref}]."
        )

    mock_llm.generate.side_effect = mock_generate

    req = AskRequest(
        question="Can student STU005 get attendance condonation under institutional policy?",
        user_id="staff_user",
    )
    res = answer_question(req, llm_client=mock_llm)

    assert mock_llm.generate.call_count == 1
    assert "STU005" in res.answer
    assert len(res.sources) >= 1
    assert res.confidence >= 0.40

    # Verify both document and database sections in prompt
    assert len(captured_prompts) == 1
    prompt = captured_prompts[0]
    assert "--- RETRIEVED DOCUMENT EVIDENCE ---" in prompt
    assert "--- DATABASE RECORDS ---" in prompt


# --------------------------------------------------------------------------
# Test 4: Missing Evidence
# --------------------------------------------------------------------------
def test_missing_evidence_returns_standard_fallback(mock_llm):
    """Verifies questions with zero matching institutional evidence return standard refusal."""
    req = AskRequest(
        question="What is the scholarship policy for international exchange students in Tokyo?",
        user_id="staff_user",
    )
    res = answer_question(req, llm_client=mock_llm)

    assert (
        res.answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
        or "outside the scope" in res.answer.lower()
        or "could not find sufficient" in res.answer.lower()
    )
    assert res.confidence == 0.0


# --------------------------------------------------------------------------
# Test 5: Irrelevant / Out-of-Domain Question
# --------------------------------------------------------------------------
def test_irrelevant_question_short_circuits(mock_llm):
    """Verifies UNSUPPORTED_QUERY short-circuits before LLM with zero inference calls."""
    for q in ["Who won yesterday's football match?", "What is the capital of Japan?"]:
        req = AskRequest(question=q, user_id="staff_user")
        res = answer_question(req, llm_client=mock_llm)

        assert mock_llm.generate.call_count == 0, f"LLM was called for irrelevant query '{q}'!"
        assert res.confidence == 0.0
        assert res.query_type == "UNSUPPORTED_QUERY"
        assert res.sources == []


# --------------------------------------------------------------------------
# Test 6: Ollama Unavailable (Connection Failure)
# --------------------------------------------------------------------------
def test_ollama_unavailable_engages_degraded_fallback(mock_llm):
    """Verifies that when Ollama is offline, system fails gracefully into degraded extractive mode."""
    mock_llm.generate.side_effect = OllamaConnectionError("Ollama daemon is offline")

    req = AskRequest(
        question="What is the procedure for semester grade re-evaluation?",
        user_id="staff_user",
    )
    res = answer_question(req, llm_client=mock_llm)

    # Must not raise an unhandled exception or return empty answer
    assert res.answer, "Degraded answer must not be empty"
    assert res.confidence <= 0.60
    assert res.query_type == "DEGRADED_MODE"
    assert len(res.sources) > 0


# --------------------------------------------------------------------------
# Test 7: Malformed Model Response Handling
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "malformed_output",
    [
        "",
        "   ",
        '{"error": "model out of memory"}',
        "error: daemon failure",
        "null",
        "none",
    ],
)
def test_malformed_empty_or_error_model_response(mock_llm, malformed_output):
    """Verifies that empty, whitespace, or error strings from Ollama trigger degraded mode cleanly."""
    mock_llm.generate.return_value = malformed_output

    req = AskRequest(
        question="What is the procedure for semester grade re-evaluation?",
        user_id="staff_user",
    )
    res = answer_question(req, llm_client=mock_llm)

    assert res.answer, "Response must not be empty"
    assert res.query_type == "DEGRADED_MODE"
    assert len(res.sources) > 0


def test_malformed_hallucinated_citation_rejected(mock_llm):
    """Verifies that draft answer with fabricated/ungrounded citation fails validation and returns standard fallback."""
    mock_llm.generate.return_value = (
        "Students need 75% attendance for examinations [hallucinated_fake_citation_999]."
    )

    req = AskRequest(
        question="What is the hostel quiet hours policy?",
        user_id="staff_user",
    )
    res = answer_question(req, llm_client=mock_llm)

    assert res.answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.sources == []
    assert res.confidence == 0.0


# --------------------------------------------------------------------------
# Test 8: Strict Offline Security Guard
# --------------------------------------------------------------------------
def test_ollama_client_offline_url_enforcement():
    """Verifies that non-local hostnames are strictly rejected to guarantee air-gap compliance."""
    # Disallowed external endpoints
    for bad_url in [
        "https://api.openai.com/v1",
        "http://ollama.mycompany.cloud:11434",
        "https://models.external.org",
        "http://192.168.1.100:11434",
    ]:
        with pytest.raises(OllamaConnectionError, match="OFFLINE VIOLATION"):
            OllamaClient(base_url=bad_url)

    # Allowed local endpoints
    for good_url in [
        "http://127.0.0.1:11434",
        "http://localhost:11434",
        "http://host.docker.internal:11434",
        "http://ollama:11434",
    ]:
        client = OllamaClient(base_url=good_url)
        assert client.base_url.startswith("http://")


# --------------------------------------------------------------------------
# Test 9: Model Configuration & 8GB RAM Constraint
# --------------------------------------------------------------------------
def test_configured_model_and_ram_profiles():
    """Verifies that configured model and hardware profiles respect the 8GB RAM constraint."""
    # 1. Configured local model name
    assert settings.llm_model == "institution-qa"
    assert "11434" in settings.ollama_base_url

    # 2. Hardware profile configuration
    profiles = load_hardware_profiles()
    assert "low_ram" in profiles
    assert "cpu_light" in profiles

    for name, prof in profiles.items():
        opts = prof.options
        # Context window capped to prevent memory explosion
        assert opts.get("num_ctx", 4096) <= 4096, f"Profile {name} num_ctx > 4096"
        # Predict tokens bounded
        assert opts.get("num_predict", 400) <= 512, f"Profile {name} num_predict > 512"
        # Batch size configured for stable CPU/GPU throughput
        assert opts.get("num_batch", 512) >= 512, f"Profile {name} num_batch < 512"

    # Active profile selection
    active = get_active_hardware_profile()
    assert active is not None
    assert active.options.get("num_ctx") <= 4096
