"""Integration tests for Step E6 features:

- Liveness and readiness endpoints
- CORS configuration
- Optional Service Token authentication
- Schema mapping configuration loader
- Reindex database view refresh
"""

import os
from pathlib import Path
import pytest
from starlette.testclient import TestClient

from app.core.config import settings
from app.main import app
from scripts.reindex import refresh_database_views

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_liveness_endpoint():
    """Verify lightweight liveness probe returns HTTP 200 alive."""
    client = TestClient(app)
    resp = client.get("/api/v1/health/liveness")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "alive"
    assert "version" in data
    assert "timestamp" in data


def test_readiness_endpoint():
    """Verify deep readiness probe checks database, vectorstore, and LLM."""
    client = TestClient(app)
    resp = client.get("/api/v1/health/readiness")
    assert resp.status_code in (200, 503)
    data = resp.json()
    assert "status" in data
    assert "components" in data
    assert "database" in data["components"]
    assert "vectorstore" in data["components"]
    assert "llm" in data["components"]


def test_cors_headers_present():
    """Verify CORS headers are returned for allowed origins."""
    client = TestClient(app)
    resp = client.options(
        "/api/v1/ask",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.status_code == 200
    assert "access-control-allow-origin" in resp.headers


def test_service_token_enforcement(monkeypatch):
    """Verify that setting SERVICE_TOKEN enforces authentication on /ask."""
    monkeypatch.setenv("SERVICE_TOKEN", "test-secret-token-xyz")
    assert settings.service_token == "test-secret-token-xyz"

    client = TestClient(app)

    # 1. Request without token is rejected with HTTP 401
    resp_unauth = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?"},
    )
    assert resp_unauth.status_code == 401
    assert "service token" in resp_unauth.json()["detail"].lower()

    # 2. Request with invalid token is rejected with HTTP 401
    resp_bad = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?"},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert resp_bad.status_code == 401

    # 3. Request with valid token passes through
    resp_valid = client.post(
        "/api/v1/ask",
        json={"question": "What is the CGPA of student STU001?", "user_id": "staff_user"},
        headers={"Authorization": "Bearer test-secret-token-xyz"},
    )
    assert resp_valid.status_code == 200

    # 4. Health endpoints remain public without service token
    resp_health = client.get("/api/v1/health/liveness")
    assert resp_health.status_code == 200


def test_schema_mapping_configuration_loaded():
    """Verify config/schema_mapping.yaml loads and contains table mappings."""
    mapping = settings.schema_mapping
    assert isinstance(mapping, dict)
    assert "tables" in mapping
    assert "students" in mapping["tables"]
    assert "schedules" in mapping["tables"]
    assert "companies" in mapping["tables"]


def test_reindex_refresh_database_views():
    """Verify reindex script refreshes database views and counts rows."""
    db_file = PROJECT_ROOT / "data" / "database" / "institution.db"
    res = refresh_database_views(db_file)
    assert res["status"] == "ok"
    assert "tables" in res
    assert res["tables"]["students"] > 0
    assert res["tables"]["schedules"] > 0
