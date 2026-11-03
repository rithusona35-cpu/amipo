"""AMYPO Institutional QA System - Python Integration Client (Step E6).

Demonstrates:
- Clean encapsulation in an importable SDK client.
- Liveness and readiness health checks.
- Document, Database, and Hybrid Question Answering.
- Session memory management for conversational workflows.
- Handling clean refusals vs. exceptions.
- Optional service token authentication.
"""

import os
from typing import Any, Dict, List, Optional
import uuid

import requests


class AmypoQAClient:
    """Python client for AMYPO's Local Question-Answering Service."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        service_token: Optional[str] = None,
        timeout_seconds: float = 35.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.service_token = service_token or os.environ.get("SERVICE_TOKEN")
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()

    def _headers(self, request_id: Optional[str] = None, session_id: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "X-Request-ID": request_id or uuid.uuid4().hex[:8],
        }
        if session_id:
            headers["X-Session-Id"] = session_id
        if self.service_token:
            headers["Authorization"] = f"Bearer {self.service_token}"
        return headers

    def check_liveness(self) -> Dict[str, Any]:
        """Verifies that the web service process is alive."""
        resp = self.session.get(f"{self.base_url}/api/v1/health/liveness", timeout=5.0)
        resp.raise_for_status()
        return resp.json()

    def check_readiness(self) -> Dict[str, Any]:
        """Deep check verifying database, vectorstore, and Ollama connectivity."""
        resp = self.session.get(f"{self.base_url}/api/v1/health/readiness", timeout=10.0)
        return {"status_code": resp.status_code, "data": resp.json()}

    def ask(
        self,
        question: str,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Submits a question to the pipeline and returns contract-valid AskResponse."""
        payload = {
            "question": question,
            "user_id": user_id,
        }
        headers = self._headers(request_id=request_id, session_id=session_id)
        resp = self.session.post(
            f"{self.base_url}/api/v1/ask",
            json=payload,
            headers=headers,
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
        return resp.json()

    def submit_feedback(
        self,
        request_id: str,
        rating: int,
        feedback_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Submits an end-user rating and comment for a previously answered query."""
        payload = {
            "request_id": request_id,
            "rating": rating,
            "feedback_text": feedback_text,
        }
        resp = self.session.post(
            f"{self.base_url}/api/v1/feedback",
            json=payload,
            headers=self._headers(),
            timeout=5.0,
        )
        resp.raise_for_status()
        return resp.json()


# =============================================================================
# Demonstration / Smoke Run
# =============================================================================
if __name__ == "__main__":
    client = AmypoQAClient(base_url="http://127.0.0.1:8000")

    print("1. Checking Liveness...")
    try:
        live = client.check_liveness()
        print("   Liveness:", live)
    except Exception as e:
        print("   Server not reachable at localhost:8000:", e)
        exit(0)

    print("\n2. Checking Readiness...")
    ready = client.check_readiness()
    print("   Readiness:", ready)

    print("\n3. Asking In-Scope Document Question...")
    doc_res = client.ask(
        question="What is the minimum attendance required to write exams?",
        user_id="student_aarav",
    )
    print(f"   Answer: {doc_res['answer']}")
    print(f"   Sources: {[s['record_id'] for s in doc_res['sources']]}")
    print(f"   Confidence: {doc_res['confidence']}")

    print("\n4. Asking Relational Database Question...")
    db_res = client.ask(
        question="What is the CGPA of student STU001?",
        user_id="staff_user",
    )
    print(f"   Answer: {db_res['answer']}")

    print("\n5. Testing Multi-Turn Session Memory...")
    sess_id = f"test_session_{uuid.uuid4().hex[:6]}"
    turn1 = client.ask("Who is the instructor for CS301?", user_id="staff_user", session_id=sess_id)
    print(f"   Turn 1 Answer: {turn1['answer']}")

    turn2 = client.ask("What room does their class meet in?", user_id="staff_user", session_id=sess_id)
    print(f"   Turn 2 Answer: {turn2['answer']}")

    print("\n6. Testing Out-of-Scope Clean Refusal...")
    refusal = client.ask("What is the recipe for chocolate cake?", user_id="student_aarav")
    print(f"   Refusal Answer: {refusal['answer']}")
    print(f"   Confidence: {refusal['confidence']} (Expected: 0.0)")
