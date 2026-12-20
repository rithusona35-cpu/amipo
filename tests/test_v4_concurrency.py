"""V4.10 Concurrency Preservation & Overload Recovery Suite."""

import asyncio
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace
import pytest
from fastapi import HTTPException, Response
from fastapi.testclient import TestClient

from app.api import ask
from app.core.auth import create_offline_token
from app.main import app
from app.models.schemas import AskRequest, AskResponse

client = TestClient(app)


def test_v4_10_sequential_overload_and_post_overload_recovery(monkeypatch, tmp_path):
    """Verifies >=30 sequential requests (0 503s), deliberate overload 503s, and >=10 post-overload sequential recoveries."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AUTH_SECRET_KEY", "v4-concurrency-hmac-secret-key-min-32-chars!")
    monkeypatch.setenv("SERVICE_TOKEN", "")
    staff_tok = create_offline_token("staff_user", "staff")
    hdrs = {"Authorization": f"Bearer {staff_tok}"}

    # 1. 30 sequential mixed deterministic/OOD requests -> zero unexpected 503s
    seq_questions = [
        "How many students are admitted in CSE?",
        "What is the capital of France?",
        "What is the CGPA of student STU001?",
        "What are the hostel curfew timings?",
    ]
    seq_statuses = []
    for i in range(32):
        q = seq_questions[i % len(seq_questions)]
        res = client.post("/api/v1/ask", json={"question": q}, headers=hdrs)
        seq_statuses.append(res.status_code)
    assert all(s == 200 for s in seq_statuses), f"Unexpected sequential statuses: {seq_statuses}"

    # 2. Deliberate overload against BoundedSemaphore(1) -> clean HTTP 503s, then post-overload recovery
    sem = threading.BoundedSemaphore(1)
    release_blocker = threading.Event()
    blocker_entered = threading.Event()

    def gated_worker(*args, **kwargs):
        if not blocker_entered.is_set():
            blocker_entered.set()
            release_blocker.wait(timeout=1.5)
        return AskResponse(answer="Recovered response", sources=[], confidence=0.8)

    monkeypatch.setattr(ask, "get_concurrency_semaphore", lambda: sem)
    monkeypatch.setattr(ask, "answer_question", gated_worker)
    monkeypatch.setattr(ask, "settings", SimpleNamespace(concurrency_limit=1, concurrency_timeout_seconds=0.05, request_timeout_seconds=2.0))
    monkeypatch.setattr("app.core.auth.authenticate_and_authorize_request", lambda *a, **k: None)

    async def _run_overload():
        t1 = asyncio.create_task(
            ask.ask_question(AskRequest(question="First inflight"), SimpleNamespace(headers={}, state=SimpleNamespace()), Response())
        )
        await asyncio.sleep(0.03)
        assert blocker_entered.is_set()

        overload_codes = []
        for i in range(4):
            try:
                await ask.ask_question(
                    AskRequest(question=f"Overload {i}"),
                    SimpleNamespace(headers={}, state=SimpleNamespace()),
                    Response(),
                )
            except HTTPException as exc:
                overload_codes.append(exc.status_code)

        release_blocker.set()
        res1 = await t1
        return res1, overload_codes

    res1, overload_codes = asyncio.run(_run_overload())
    assert res1.answer == "Recovered response"
    assert overload_codes == [503, 503, 503, 503]

    # 3. 12 post-overload sequential calls must all succeed (zero permit leaks)
    async def _run_post():
        outs = []
        for i in range(12):
            r = await ask.ask_question(
                AskRequest(question=f"Post-overload {i}"),
                SimpleNamespace(headers={}, state=SimpleNamespace()),
                Response(),
            )
            outs.append(r.answer)
        return outs

    post_outs = asyncio.run(_run_post())
    assert len(post_outs) == 12
    assert all(a == "Recovered response" for a in post_outs)
    assert sem.acquire(blocking=False) is True
    sem.release()
