"""Evaluation API Adapter (Step C6).

Provides an HTTP client adapter so the official evaluation harness can execute
against the live FastAPI server (/api/v1/ask) unchanged.
"""

import logging
from typing import Any, Dict, List, Optional
import requests

from app.models.schemas import AskRequest, AskResponse, SourceCitation

logger = logging.getLogger("eval_adapter")

DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_ASK_ENDPOINT = f"{DEFAULT_API_BASE_URL}/api/v1/ask"
DEFAULT_HEALTH_ENDPOINT = f"{DEFAULT_API_BASE_URL}/api/v1/health"


class ApiEvaluationAdapter:
    """HTTP Client Adapter routing benchmark queries to the live FastAPI QA service."""

    def __init__(
        self,
        endpoint_url: str = DEFAULT_ASK_ENDPOINT,
        timeout: int = 60,
    ):
        self.endpoint_url = endpoint_url
        self.timeout = timeout
        self.session = requests.Session()

    def check_health(self) -> bool:
        """Verifies if the API server is ready and responding."""
        try:
            ready_url = self.endpoint_url.replace("/ask", "/ready")
            resp = self.session.get(ready_url, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("status") in ("ready", "ok")
            # Fallback to /health
            health_url = self.endpoint_url.replace("/ask", "/health")
            resp = self.session.get(health_url, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                return data.get("status") in ("healthy", "ready", "ok")
        except Exception as exc:
            logger.warning("API health/ready check failed at %s: %s", self.endpoint_url, exc)
        return False

    def answer_question(
        self,
        request: AskRequest,
        session_id: Optional[str] = None,
        request_id: Optional[str] = None,
        **kwargs: Any,
    ) -> AskResponse:
        """Sends AskRequest via HTTP POST to /api/v1/ask with session headers."""
        headers = {"Content-Type": "application/json"}
        if session_id:
            headers["X-Session-Id"] = str(session_id)
        if request_id:
            headers["X-Request-ID"] = str(request_id)

        payload = {
            "question": request.question,
            "user_id": request.user_id,
        }

        try:
            resp = self.session.post(
                self.endpoint_url,
                json=payload,
                headers=headers,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()

            sources = [
                SourceCitation(
                    record_id=s.get("record_id", ""),
                    source_type=s.get("source_type", "document"),
                    snippet=s.get("snippet", ""),
                    citation_tag=s.get("citation_tag", ""),
                )
                for s in data.get("sources", [])
            ]

            return AskResponse(
                answer=data.get("answer", ""),
                sources=sources,
                confidence=float(data.get("confidence", 0.0)),
                query_type=data.get("query_type") or resp.headers.get("X-Query-Type"),
            )
        except Exception as exc:
            logger.error("HTTP request to %s failed: %s", self.endpoint_url, exc)
            # Graceful fallback: return clear error response
            return AskResponse(
                answer=f"Error connecting to QA API service: {exc}",
                sources=[],
                confidence=0.0,
                query_type="ERROR",
            )


# Global singleton adapter instance
default_api_adapter = ApiEvaluationAdapter()


def ask_api(
    request: AskRequest,
    session_id: Optional[str] = None,
    request_id: Optional[str] = None,
    **kwargs: Any,
) -> AskResponse:
    """Callable adapter interface mimicking in-process answer_question."""
    return default_api_adapter.answer_question(
        request=request,
        session_id=session_id,
        request_id=request_id,
        **kwargs,
    )
