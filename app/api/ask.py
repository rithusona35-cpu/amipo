"""Question-answering API router with request tracing and concurrency protection."""

import asyncio
import logging
import threading
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.config import settings
from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest, AskResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Question Answering"])

_CONCURRENCY_SEMAPHORE: Optional[threading.BoundedSemaphore] = None
_TIME_TO_FIRST_ANSWER: Optional[float] = None
_COLD_START_LOCK = threading.Lock()


def get_time_to_first_answer() -> Optional[float]:
    """Returns elapsed seconds from server startup to completion of first answer."""
    if _TIME_TO_FIRST_ANSWER is not None:
        return _TIME_TO_FIRST_ANSWER
    try:
        from app.core.readiness import get_warmup_seconds
        return get_warmup_seconds()
    except Exception:
        return None


def set_time_to_first_answer(val: float) -> None:
    """Sets the cold start time to first answer (e.g. from startup warm-up)."""
    global _TIME_TO_FIRST_ANSWER
    with _COLD_START_LOCK:
        _TIME_TO_FIRST_ANSWER = round(float(val), 2)


def get_concurrency_semaphore() -> threading.BoundedSemaphore:
    """Initializes or returns global worker concurrency semaphore."""
    global _CONCURRENCY_SEMAPHORE
    if _CONCURRENCY_SEMAPHORE is None:
        _CONCURRENCY_SEMAPHORE = threading.BoundedSemaphore(settings.concurrency_limit)
    return _CONCURRENCY_SEMAPHORE


@router.post("/ask", response_model=AskResponse)
async def ask_question(request: AskRequest, raw_request: Request, response: Response) -> AskResponse:

    """Answers institutional questions using grounded retrieval and template SQL execution.
    
    Concurrency Guard:
        Enforces a bounded worker pool (settings.concurrency_limit) with a timeout queue
        (settings.concurrency_timeout_seconds). Prevents memory over-budget spikes by
        shedding load with HTTP 503 Busy rather than exhausting system RAM or crashing.
    """
    request_id = getattr(raw_request.state, "request_id", None) or raw_request.headers.get("X-Request-ID")
    session_id = (
        raw_request.headers.get("X-Session-Id")
        or raw_request.headers.get("x-session-id")
        or getattr(request, "session_id", None)
    )
    disable_fallback_header = raw_request.headers.get("X-Disable-Fallback") or raw_request.headers.get("x-disable-fallback")
    enable_nl_to_sql = False if disable_fallback_header in ("1", "true", "yes") else None

    logger.info(
        "[%s] API received question: '%s' (user: %s, session: %s, enable_fallback=%s)",
        request_id,
        request.question,
        request.user_id,
        session_id,
        enable_nl_to_sql,
    )

    # Authenticate and authorize request, enforcing ownership and anti-impersonation
    from app.core.auth import authenticate_and_authorize_request
    user_context = authenticate_and_authorize_request(raw_request, claimed_user_id=request.user_id)

    # Step E3: Request size guard
    if len(request.question) > 2000:
        logger.warning("[%s] Question exceeds 2000 character limit (%d chars)", request_id, len(request.question))
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Question exceeds maximum allowed length of 2000 characters.",
            headers={"X-Request-ID": request_id or ""},
        )

    semaphore = get_concurrency_semaphore()
    acquired = semaphore.acquire(blocking=False)
    req_timeout = getattr(settings, "request_timeout_seconds", 35.0)

    try:
        if not acquired:
            # Never leave a blocking acquire running after its waiter is cancelled.
            deadline = time.monotonic() + settings.concurrency_timeout_seconds
            while not acquired:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                await asyncio.sleep(min(0.01, remaining))
                acquired = semaphore.acquire(blocking=False)
            if not acquired:
                logger.warning(
                    "[%s] Concurrency limit exceeded (%d active workers); shedding load with 503 busy",
                    request_id,
                    settings.concurrency_limit,
                )
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="The institutional QA server is currently handling maximum concurrent queries. Please retry in a few moments.",
                    headers={"Retry-After": "5", "X-Request-ID": request_id or ""},
                )

        # Cancelling an await cannot stop a running thread. Keep its permit
        # until the actual pipeline returns, even after disconnect or HTTP 504.
        def run_protected():
            try:
                return answer_question(
                    request, request_id=request_id, session_id=session_id,
                    enable_nl_to_sql=enable_nl_to_sql, user_context=user_context,
                )
            finally:
                semaphore.release()

        import contextvars
        worker = asyncio.get_running_loop().run_in_executor(
            None, contextvars.copy_context().run, run_protected
        )
        acquired = False  # ownership transferred to the submitted worker
        worker.add_done_callback(lambda f: None if f.cancelled() else f.exception())
        result: AskResponse = await asyncio.wait_for(asyncio.shield(worker), float(req_timeout))

        # Measure serialisation overhead
        t_ser_0 = time.perf_counter()
        _ = result.model_dump()
        ser_ms = max(0.01, round((time.perf_counter() - t_ser_0) * 1000.0, 2))

        # Attach X-Timing per-stage header and log timing
        timing = getattr(result, "_timing", None) or {}
        norm_ms = timing.get("normalise_ms", 0.0)
        ent_ms = timing.get("entity_ms", 0.0)
        r_ms = timing.get("route_ms", timing.get("routing_ms", 0.0))
        ret_ms = timing.get("retrieve_ms", timing.get("retrieval_ms", 0.0))
        vec_ms = timing.get("vector_search_ms", 0.0)
        kw_ms = timing.get("keyword_search_ms", 0.0)
        rr_ms = timing.get("rerank_ms", 0.0)
        s_ms = timing.get("sql_ms", 0.0)
        comp_ms = timing.get("compose_ms", 0.0)
        m_ms = timing.get("llm_ms", timing.get("model_ms", 0.0))
        v_ms = timing.get("validate_ms", timing.get("validation_ms", 0.0))
        fb_ms = timing.get("fallback_ms", timing.get("refusal_ms", 0.0))
        ct_ms = timing.get("closest_topics_ms", 0.0)
        req_log_ms = timing.get("request_log_ms", 0.0)
        t_ms = timing.get("total_ms", 0.0)

        t_log_0 = time.perf_counter()
        logger.info("[%s] Request finished; assembling response headers", request_id)
        api_log_ms = max(0.01, round((time.perf_counter() - t_log_0) * 1000.0, 2))

        timing_header = (
            f"normalise={norm_ms:.1f}ms, entity={ent_ms:.1f}ms, route={r_ms:.1f}ms, "
            f"retrieve={ret_ms:.1f}ms, vector_search={vec_ms:.1f}ms, keyword_search={kw_ms:.1f}ms, "
            f"rerank={rr_ms:.1f}ms, sql={s_ms:.1f}ms, compose={comp_ms:.1f}ms, "
            f"llm={m_ms:.1f}ms, validate={v_ms:.1f}ms, fallback={fb_ms:.1f}ms, "
            f"closest-topics={ct_ms:.1f}ms, request-log={req_log_ms:.1f}ms, "
            f"serialisation={ser_ms:.1f}ms, logging={api_log_ms:.1f}ms, "
            f"routing={r_ms:.1f}ms, retrieval={ret_ms:.1f}ms, model={m_ms:.1f}ms, "
            f"validation={v_ms:.1f}ms, refusal={fb_ms:.1f}ms, total={t_ms:.1f}ms"
        )

        response.headers["X-Timing"] = timing_header
        logger.info("[%s] Request timing: %s", request_id, timing_header)

        # STEP CONTRACT 1: Move query type, intent, latency, request id into headers
        q_type = str(getattr(result, "query_type", None) or "UNKNOWN")
        intent_val = str(getattr(result, "intent", None) or getattr(result, "query_type", None) or "general")
        if q_type in ("ELIGIBILITY_CHECK", "RANK_CANDIDATES", "SKILL_GAP", "LEARNING_PATH"):
            intent_val = q_type
            q_type = "DATABASE_QUERY"
        lat_ms_val = f"{t_ms:.1f}" if timing else "0.0"
        req_id_str = str(request_id or "")

        response.headers["X-Query-Type"] = q_type
        response.headers["X-Intent"] = intent_val
        response.headers["X-Latency-Ms"] = lat_ms_val
        response.headers["X-Request-Id"] = req_id_str
        response.headers["X-Request-ID"] = req_id_str

        # STEP REFUSAL-UX 1: Enforce canonical X-Refusal-Reason values:
        # out_of_scope, no_evidence, ambiguous, needs_clarification, access_denied, degraded
        canonical_map = {
            "entity_not_found": "no_evidence",
            "not_found": "no_evidence",
            "insufficient_evidence": "no_evidence",
            "adversarial": "out_of_scope",
            "unsupported": "out_of_scope",
            "clarification": "needs_clarification",
            "short_clarifying_prompt": "needs_clarification",
        }
        refusal_reason = getattr(result, "_refusal_reason", None)
        if refusal_reason in canonical_map:
            refusal_reason = canonical_map[refusal_reason]

        if not refusal_reason:
            if getattr(result, "query_type", None) == "DEGRADED_MODE" or "degraded mode" in result.answer.lower():
                refusal_reason = "degraded"
            elif getattr(result, "query_type", None) == "ACCESS_DENIED":
                refusal_reason = "access_denied"
            elif getattr(result, "query_type", None) == "CLARIFICATION":
                refusal_reason = "needs_clarification"
            elif getattr(result, "query_type", None) == "AMBIGUOUS":
                refusal_reason = "ambiguous"
            elif getattr(result, "query_type", None) == "UNSUPPORTED_QUERY":
                refusal_reason = "out_of_scope"
            elif result.confidence == 0.0 and "could not find sufficient information" in result.answer.lower():
                refusal_reason = "no_evidence"

        valid_reasons = {"out_of_scope", "no_evidence", "ambiguous", "needs_clarification", "access_denied", "degraded"}
        if refusal_reason and refusal_reason in valid_reasons:
            response.headers["X-Refusal-Reason"] = refusal_reason
            # Distinguish missing evidence from low-confidence evidence
            ret_sources = getattr(result, "sources", [])
            has_retrieved_evidence = len(ret_sources) > 0
            if refusal_reason in ("no_evidence", "out_of_scope") and result.confidence == 0.0:
                if has_retrieved_evidence:
                    response.headers["X-Refusal-Detail"] = "low_confidence_evidence"
                else:
                    response.headers["X-Refusal-Detail"] = "missing_evidence"
            logger.info("[%s] Refusal reason set: %s (detail: %s)", request_id, refusal_reason, response.headers.get("X-Refusal-Detail", ""))

        # STEP REFUSALS Requirement 2: Expose dynamic closest topics
        closest_topics = getattr(result, "_closest_topics", None) or getattr(result, "closest_topics", None)
        if closest_topics:
            response.headers["X-Closest-Topics"] = "; ".join(closest_topics)

        # Expose non-authoritative FAQ revalidation status header (contract JSON unchanged)
        faq_meta = getattr(result, "_faq_meta", None) or {}
        if faq_meta:
            response.headers["X-FAQ-Revalidated"] = (
                f"status={faq_meta.get('status', 'none')};"
                f"matched={faq_meta.get('matched', 0)};"
                f"authoritative=false"
            )

        # Set degraded header if operating in degraded mode
        if getattr(result, "query_type", None) == "DEGRADED_MODE" or "degraded mode" in result.answer.lower():
            response.headers["X-Degraded"] = "llm_unavailable"

        # Track cold start time on first answer if not already established
        global _TIME_TO_FIRST_ANSWER
        if _TIME_TO_FIRST_ANSWER is None:
            with _COLD_START_LOCK:
                if _TIME_TO_FIRST_ANSWER is None:
                    try:
                        from app.core.readiness import get_warmup_seconds
                        warm_sec = get_warmup_seconds()
                        if warm_sec is not None:
                            _TIME_TO_FIRST_ANSWER = warm_sec
                        else:
                            from app.main import STARTUP_TIME
                            _TIME_TO_FIRST_ANSWER = round(time.time() - STARTUP_TIME, 2)
                        logger.info("Cold start complete. Time to first answer: %.2fs", _TIME_TO_FIRST_ANSWER)
                    except Exception as e:
                        logger.debug("Could not record cold start time: %s", e)

        return result
    except asyncio.TimeoutError:
        logger.error("[%s] Request exceeded maximum execution timeout of %.1fs", request_id, req_timeout)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=f"The question processing exceeded the maximum time limit ({req_timeout}s). Please try again with a more concise query.",
            headers={"X-Request-ID": request_id or ""},
        )
    except asyncio.CancelledError:
        logger.info("[%s] Client disconnected mid-request; worker retains permit until completion.", request_id)
        raise
    finally:
        if acquired:
            semaphore.release()
