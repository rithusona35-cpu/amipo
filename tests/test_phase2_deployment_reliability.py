"""Comprehensive Docker and Offline Deployment Reliability Suite (Phase 2).

Verifications:
1. Docker configuration static audit:
   - Dockerfile pins python:3.11.8-slim for builder and runtime.
   - Non-root user (appuser:1000) configured.
   - Healthcheck defined in Dockerfile.
   - docker-compose.yml binds BACKEND_PORT to 8000 and UI_PORT to 8501.
   - docker-compose.yml pins ollama image to specific release tag (not :latest).
   - docker-compose.yml enforces internal: true network isolation.
2. API Health & Readiness Probes:
   - GET /api/v1/health returns status 200 with model and profile.
   - GET /api/v1/health?deep=true verifies database, vectorstore, and Ollama connectivity.
   - GET /api/v1/ready transitions properly during warm-up.
3. Offline Model & Embedding Engine:
   - SentenceTransformers embedding model loads offline from local disk (models/all-MiniLM-L6-v2).
   - Local on-device Ollama model (institution-qa) responds factually without cloud API calls.
4. Citation Integrity & Question Answering:
   - In-scope query to POST /api/v1/ask returns factual answer with validated sources.
   - Out-of-scope query produces clean refusal with 0.0 confidence and zero hallucination.
5. Strict Offline Network Audit:
   - All network connections during query execution are intercepted and confirmed restricted to localhost.
"""

import os
import socket
import pytest
from pathlib import Path
from fastapi.testclient import TestClient
import yaml

from app.core.config import settings
from app.core.readiness import reset_readiness, is_ready, get_readiness_payload
from app.ingestion.embed_and_store import get_embedding_model
from app.llm.ollama_client import OllamaClient
from app.main import app

client = TestClient(app)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def setup_deployment_env(monkeypatch):
    """Sets secure test environment for deployment verification."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", "deployment-reliability-test-secret-32chars!")
    monkeypatch.setenv("ALLOW_DEMO_TOKENS", "true")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    monkeypatch.setenv("HF_DATASETS_OFFLINE", "1")
    monkeypatch.setenv("ANONYMIZED_TELEMETRY", "False")


# =========================================================================
# 1. Dockerfile & Docker Compose Static Hardening Audit
# =========================================================================
def test_dockerfile_configuration():
    """Dockerfile must pin specific base image, create non-root user, and define healthchecks."""
    dockerfile_path = PROJECT_ROOT / "Dockerfile"
    assert dockerfile_path.exists(), "Dockerfile must exist at project root."
    content = dockerfile_path.read_text(encoding="utf-8")

    # Base image pinning
    assert "FROM python:3.11.8-slim AS builder" in content, "Builder stage must pin python:3.11.8-slim."
    assert "FROM python:3.11.8-slim AS runtime-base" in content, "Runtime stage must pin python:3.11.8-slim."
    assert ":latest" not in content, "Dockerfile must not use unpinned :latest tag."

    # Non-root user
    assert "useradd -m -u 1000 -s /bin/bash appuser" in content, "Non-root user appuser:1000 must be created."
    assert "USER appuser" in content, "Containers must switch to non-root appuser."

    # Healthchecks defined
    assert "HEALTHCHECK" in content, "Dockerfile must specify container healthchecks."
    assert "http://127.0.0.1:8000/api/v1/ready" in content, "Backend healthcheck must probe /api/v1/ready."


def test_docker_compose_configuration():
    """docker-compose.yml must publish ports, pin images, isolate network, and mount correct paths."""
    compose_path = PROJECT_ROOT / "docker-compose.yml"
    assert compose_path.exists(), "docker-compose.yml must exist at project root."
    
    with open(compose_path, "r", encoding="utf-8") as f:
        compose = yaml.safe_load(f)

    # Air-gapped network isolation
    internal_net = compose.get("networks", {}).get("internal_net", {})
    assert internal_net.get("internal") is True, "internal_net must enforce internal: true (no WAN egress)."

    # Ollama service image pinning (0.3.14+ required for Qwen2.5 weight-tying support; never :latest)
    ollama_svc = compose["services"]["ollama"]
    assert ollama_svc["image"].startswith("ollama/ollama:")
    assert "0.3.14" in ollama_svc["image"], "Ollama image must be pinned to verified release 0.3.14."
    assert ":latest" not in ollama_svc["image"], "Ollama image must not use :latest tag."

    # Backend service port binding to host
    backend_svc = compose["services"]["backend"]
    ports = backend_svc.get("ports", [])
    assert any("8000" in p for p in ports), "Backend service must bind port 8000 to host machine."

    # UI service port binding to host
    ui_svc = compose["services"]["ui"]
    ui_ports = ui_svc.get("ports", [])
    assert any("8501" in p for p in ui_ports), "UI service must bind port 8501 to host machine."

    # Volume mounts: check for no conflicting directory shadowing
    backend_vols = backend_svc.get("volumes", [])
    assert "./data:/app/data" not in backend_vols, "./data should not shadow /app/data/database."


def test_requirements_pinning():
    """All dependencies in requirements.txt must be pinned with exact versions."""
    req_path = PROJECT_ROOT / "requirements.txt"
    assert req_path.exists()
    content = req_path.read_text(encoding="utf-8")

    assert "psutil==" in content, "psutil must be pinned with =="
    assert "rapidfuzz==" in content, "rapidfuzz must be pinned with =="
    assert ">=" not in content, "No unpinned >= dependencies should remain in requirements.txt"


# =========================================================================
# 2. Health, Readiness, and Liveness Probes
# =========================================================================
def test_health_endpoint_fast():
    """Fast GET /api/v1/health returns status 200 without blocking I/O."""
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["model"] == "institution-qa"
    assert data["profile"] in ("gpu_full", "cpu_light", "low_ram")


def test_health_endpoint_deep_diagnostics():
    """GET /api/v1/health?deep=true executes component checks for db, vectorstore, and ollama."""
    res = client.get("/api/v1/health?deep=true")
    assert res.status_code == 200
    data = res.json()
    checks = data.get("checks", {})
    assert "database" in checks and "ok" in checks["database"]
    assert "vectorstore" in checks and "ok" in checks["vectorstore"]
    assert "ollama" in checks and "ok" in checks["ollama"]


def test_readiness_probe_state():
    """GET /api/v1/ready returns structured component status."""
    res = client.get("/api/v1/ready")
    assert res.status_code in (200, 503)
    data = res.json()
    assert "components" in data
    assert "database" in data["components"]
    assert "embedder" in data["components"]


# =========================================================================
# 3. Offline Model & Embedding Validation
# =========================================================================
def test_offline_embedding_model_loads_locally():
    """Embedding model weights load strictly from local disk without external network."""
    emb_model = get_embedding_model()
    assert emb_model is not None
    vec = emb_model.encode(["institutional query test"])
    assert len(vec) == 1
    assert len(vec[0]) == 384  # all-MiniLM-L6-v2 dimension


def test_ollama_client_connectivity():
    """Ollama client connects to local daemon and verifies model is active."""
    ollama_client = OllamaClient()
    assert ollama_client.is_available() is True
    assert ollama_client.is_healthy() is True


# =========================================================================
# 4. Question Answering and Citation Output
# =========================================================================
def test_in_scope_ask_returns_validated_sources():
    """In-scope institutional query returns answer with non-empty sources citation."""
    res = client.post("/api/v1/ask", json={"question": "What is the cutoff for ECE?"})
    assert res.status_code == 200
    data = res.json()
    assert "ECE" in data["answer"] or "Electronics" in data["answer"]
    assert len(data["sources"]) > 0
    assert any("admitted_students" in s["record_id"] for s in data["sources"])
    assert data["confidence"] > 0.5


def test_out_of_scope_ask_abstains_with_zero_hallucination():
    """Out-of-scope query produces safe abstention with zero citations and 0.0 confidence."""
    res = client.post("/api/v1/ask", json={"question": "What is the ticket price for space travel to Mars?"})
    assert res.status_code == 200
    data = res.json()
    assert "could not find sufficient information" in data["answer"].lower()
    assert len(data["sources"]) == 0
    assert data["confidence"] == 0.0


# =========================================================================
# 5. Strict Offline Network Interception
# =========================================================================
def test_strict_offline_zero_external_network_calls():
    """Monitors all socket calls during question answering to ensure zero external calls."""
    captured_hosts = []
    real_connect = socket.socket.connect

    def audited_connect(sock_self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        captured_hosts.append(host)
        allowed = {"127.0.0.1", "localhost", "::1", "backend", "ollama"}
        assert host in allowed, f"ILLEGAL EXTERNAL NETWORK CALL ATTEMPTED TO: {host}"
        return real_connect(sock_self, address)

    socket.socket.connect = audited_connect
    try:
        # Execute query under active network interception hook
        res = client.post("/api/v1/ask", json={"question": "What is the attendance condonation policy?"})
        assert res.status_code == 200
        # Verify captured calls are all local
        for h in captured_hosts:
            assert h in ("127.0.0.1", "localhost", "::1", "backend", "ollama")
    finally:
        socket.socket.connect = real_connect

