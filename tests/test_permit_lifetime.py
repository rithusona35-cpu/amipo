import asyncio
import threading
from types import SimpleNamespace
import pytest
from fastapi import HTTPException, Response
from app.api import ask
from app.models.schemas import AskRequest, AskResponse

@pytest.mark.parametrize("case", ["cancel_wait", "cancel_work", "timeout", "failure", "success", "busy"])
def test_permit_lifetime(monkeypatch, case):
    sem = threading.BoundedSemaphore(1)
    started, finish = threading.Event(), threading.Event()
    def worker(*args, **kwargs):
        started.set()
        finish.wait(2)
        if case == "failure":
            raise ValueError("worker")
        return AskResponse(answer="ok", sources=[], confidence=0)
    monkeypatch.setattr(ask, "settings", SimpleNamespace(concurrency_limit=1, concurrency_timeout_seconds=.1, request_timeout_seconds=.1))
    monkeypatch.setattr(ask, "get_concurrency_semaphore", lambda: sem)
    monkeypatch.setattr(ask, "answer_question", worker)
    monkeypatch.setattr("app.core.auth.authenticate_and_authorize_request", lambda *a, **k: None)
    async def run():
        if case in ("cancel_wait", "busy"):
            sem.acquire()
        else:
            if case in ("failure", "success"):
                finish.set()
        task = asyncio.create_task(ask.ask_question(AskRequest(question="Check policy"), SimpleNamespace(headers={}, state=SimpleNamespace()), Response()))
        await asyncio.sleep(.03)
        try:
            if case.startswith("cancel"):
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            elif case in ("timeout", "busy"):
                with pytest.raises(HTTPException) as err:
                    await task
                assert err.value.status_code == (504 if case == "timeout" else 503)
            elif case == "failure":
                with pytest.raises(ValueError):
                    await task
            else:
                assert (await task).answer == "ok"
            if case in ("timeout", "cancel_work"):
                assert started.is_set() and not sem.acquire(False)
        finally:
            finish.set()
            if case in ("cancel_wait", "busy"):
                sem.release()
        await asyncio.sleep(.15)
        assert sem.acquire(False)
        assert not sem.acquire(False)
    asyncio.run(run())
