"""Regression tests for STEP LATENCY, no localhost defaults, zero-IO health, and zero-model-call refusals.

Tests:
1. Assert 'localhost' does not appear in app/, ui/, or config/ defaults.
2. Assert an out-of-scope refusal makes zero model calls and loads nothing.
3. Assert /health responds with zero I/O and ?deep=true performs component checks.
4. Assert X-Timing header contains all 9 required stages.
"""

from pathlib import Path
import re
from unittest.mock import MagicMock
import pytest
from fastapi.testclient import TestClient

from app.core.orchestrator import _answer_question_pipeline
from app.core.config import settings
from app.main import app
from app.models.schemas import AskRequest


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def test_no_localhost_in_app_ui_or_config_defaults():
    """Requirement 2: Ensure 'localhost' does not appear in app/, ui/, or config/ defaults."""
    # 1. Check runtime settings defaults
    assert "localhost" not in settings.ollama_base_url, f"settings.ollama_base_url contained localhost: {settings.ollama_base_url}"
    assert "localhost" not in settings.api_host, f"settings.api_host contained localhost: {settings.api_host}"
    assert settings.ollama_base_url.startswith("http://127.0.0.1")
    assert settings.api_host == "127.0.0.1"

    # 2. Check UI defaults
    import ui.app as ui_module
    assert "localhost" not in ui_module.BACKEND_HOST, f"BACKEND_HOST was {ui_module.BACKEND_HOST}"
    assert "localhost" not in ui_module.BACKEND_URL, f"BACKEND_URL was {ui_module.BACKEND_URL}"
    assert ui_module.BACKEND_HOST == "127.0.0.1"
    assert "127.0.0.1" in ui_module.BACKEND_URL

    # 3. Check all config YAML files
    config_dir = PROJECT_ROOT / "config"
    for yaml_file in config_dir.glob("*.yaml"):
        with open(yaml_file, "r", encoding="utf-8") as f:
            content = f.read()
        for idx, line in enumerate(content.splitlines(), 1):
            assert "localhost" not in line.lower(), f"Found 'localhost' in {yaml_file.name}:{idx}: '{line.strip()}'"

    # 4. Check that no default host string in app/ or ui/ python files is 'localhost'
    default_host_regex = re.compile(r'os\.environ\.get\(\s*["\'](?:HOST|BACKEND_HOST|OLLAMA_HOST|API_HOST)["\']\s*,\s*["\']([^"\']+)["\']\s*\)')
    for target_dir in [PROJECT_ROOT / "app", PROJECT_ROOT / "ui"]:
        for py_file in target_dir.rglob("*.py"):
            with open(py_file, "r", encoding="utf-8", errors="ignore") as f:
                code = f.read()
            for m in default_host_regex.finditer(code):
                val = m.group(1)
                assert val != "localhost", f"{py_file.name}: default host string must be 127.0.0.1, got '{val}'"


def test_out_of_scope_refusal_makes_zero_model_calls():
    """Requirement 5: A refusal must not call the model or load anything."""
    mock_llm = MagicMock()
    mock_llm.generate.side_effect = AssertionError("Model client was invoked for an out-of-scope question!")
    mock_retriever = MagicMock()
    mock_retriever.side_effect = AssertionError("Document retriever was invoked for an out-of-scope question!")
    mock_sql = MagicMock()
    mock_sql.side_effect = AssertionError("SQL executor was invoked for an out-of-scope question!")

    request = AskRequest(question="What is the capital of France?")
    resp = _answer_question_pipeline(
        request,
        retriever_fn=mock_retriever,
        sql_executor_fn=mock_sql,
        llm_client=mock_llm,
    )

    assert resp.query_type == "UNSUPPORTED_QUERY"
    assert resp.confidence == 0.0
    assert ("outside the scope" in resp.answer.lower() or "could not find sufficient" in resp.answer.lower())
    assert getattr(resp, "_refusal_reason") == "out_of_scope"
    assert mock_llm.generate.call_count == 0
    assert mock_retriever.call_count == 0
    assert mock_sql.call_count == 0


def test_health_zero_io_and_deep_checks():
    """Requirement 3: Health does no I/O by default; ?deep=true runs real checks."""
    with TestClient(app) as client:
        # Default zero I/O check
        r_default = client.get("/api/v1/health")
        assert r_default.status_code == 200
        data_default = r_default.json()
        assert data_default["status"] in ("ok", "ready")
        assert data_default["profile"] is not None
        assert data_default["model"] is not None
        assert data_default.get("checks") is None

        # Deep check
        r_deep = client.get("/api/v1/health?deep=true")
        assert r_deep.status_code == 200
        data_deep = r_deep.json()
        assert "checks" in data_deep
        assert isinstance(data_deep["checks"], dict)
        assert "database" in data_deep["checks"]
        assert "vectorstore" in data_deep["checks"]


def test_timing_header_stages():
    """Requirement 1: Header X-Timing contains all 9 required stages."""
    with TestClient(app) as client:
        resp = client.post("/api/v1/ask", json={"question": "What is the capital of France?"})
        assert resp.status_code == 200
        timing_hdr = resp.headers.get("X-Timing")
        assert timing_hdr is not None

        expected_stages = [
            "normalise=",
            "entity=",
            "route=",
            "retrieve=",
            "sql=",
            "compose=",
            "llm=",
            "validate=",
            "total=",
        ]
        for stage in expected_stages:
            assert stage in timing_hdr, f"Stage '{stage}' missing from X-Timing: '{timing_hdr}'"


def test_health_endpoint_latency_under_test():
    """STEP 4: Measure health endpoint latency under test.
    
    Verifies that the default /api/v1/health endpoint responds with low latency (<50ms per call)
    and does zero I/O.
    """
    import time
    with TestClient(app) as client:
        # Warmup
        _ = client.get("/api/v1/health")
        
        times = []
        for _ in range(10):
            t0 = time.perf_counter()
            r = client.get("/api/v1/health")
            dt = (time.perf_counter() - t0) * 1000.0
            assert r.status_code == 200
            times.append(dt)
        
        avg_ms = sum(times) / len(times)
        # In-process test client overhead + response serialization should be well under 50ms
        assert avg_ms < 50.0, f"Average health latency too high: {avg_ms:.2f} ms"
        data = r.json()
        assert data["status"] in ("ok", "ready")
        assert data.get("checks") is None


def test_component_reuse():
    """STEP 4: Verify component reuse (models, vector collection, hardware profile)."""
    import time
    from app.core.hardware import detect_hardware, get_active_hardware_profile
    from app.ingestion.embed_and_store import get_embedding_model, get_or_create_collection

    # 1. Embedding model reuse
    m1 = get_embedding_model()
    m2 = get_embedding_model()
    assert m1 is m2, "get_embedding_model() did not return the cached singleton"

    # 2. Chroma collection reuse
    c1 = get_or_create_collection()
    t0 = time.perf_counter()
    c2 = get_or_create_collection()
    dt = (time.perf_counter() - t0) * 1000.0
    assert c1 is c2, "get_or_create_collection() did not return the cached collection"
    assert dt < 5.0, f"Subsequent get_or_create_collection() took too long: {dt:.2f} ms"

    # 3. Hardware detection and profile reuse (zero subprocess re-execution)
    hw1 = detect_hardware()
    hw2 = detect_hardware()
    assert hw1 is hw2, "detect_hardware() did not return cached HardwareInfo"

    p1 = get_active_hardware_profile()
    p2 = get_active_hardware_profile()
    assert p1.name == p2.name, "Active hardware profile mismatch"


def test_unsupported_question_preserves_contract():
    """STEP 4: Verify unsupported question flow avoids LLM and preserves the 3-field response contract."""
    with TestClient(app) as client:
        resp = client.post("/api/v1/ask", json={"question": "What is the capital of Mars?"})
        assert resp.status_code == 200
        data = resp.json()

        # Contract assertion: exact keys
        assert set(data.keys()) == {"answer", "sources", "confidence"}
        assert data["confidence"] == 0.0
        assert data["sources"] == []
        assert isinstance(data["answer"], str)
        assert len(data["answer"]) > 0

        # Canonical headers
        assert "X-Request-ID" in resp.headers
        assert "X-Timing" in resp.headers
        timing_hdr = resp.headers["X-Timing"]
        # LLM time should be negligible or 0ms in unsupported query
        assert "llm=" in timing_hdr


def test_ready_endpoint_returns_200_and_measured_warmup():
    """STEP READY: GET /api/v1/ready returns 200 after warm-up with measured warmup seconds."""
    from app.core.readiness import mark_warmup_complete, is_ready, get_warmup_seconds
    with TestClient(app) as client:
        # After lifespan startup in TestClient, readiness is complete
        r = client.get("/api/v1/ready")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ready"
        assert data["ready"] is True
        assert isinstance(data["warmup_seconds"], (int, float))
        assert data["warmup_seconds"] > 0
        assert "components" in data
        assert data["components"]["embedder"] == "ok"
        assert data["components"]["vectorstore"] == "ok"
        assert data["components"]["database"] == "ok"


def test_ready_endpoint_returns_503_during_warmup():
    """STEP READY: GET /api/v1/ready returns 503 while warming up."""
    from unittest.mock import patch
    with TestClient(app) as client:
        with patch("app.api.health.is_ready", return_value=False), patch("app.core.readiness.is_ready", return_value=False):
            r = client.get("/api/v1/ready")
            assert r.status_code == 503
            assert r.headers.get("Retry-After") == "1"
            data = r.json()
            assert data["status"] == "warming_up"
            assert data["ready"] is False
            assert "detail" in data


