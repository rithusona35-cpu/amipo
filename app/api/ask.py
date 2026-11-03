"""Question-answering API router with request tracing and concurrency protection."""

import asyncio
import logging
import threading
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
    global _TIME_TO_FIRST_ANSWER
    return _TIME_TO_FIRST_ANSWER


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
    session_id = raw_request.headers.get("X-Session-Id") or raw_request.headers.get("x-session-id")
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
            acquired = await asyncio.to_thread(semaphore.acquire, timeout=settings.concurrency_timeout_seconds)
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

        # Offload synchronous orchestrator pipeline to threadpool with per-request timeout guard
        result: AskResponse = await asyncio.wait_for(
            asyncio.to_thread(
                answer_question,
                request,
                request_id=request_id,
                session_id=session_id,
                enable_nl_to_sql=enable_nl_to_sql,
            ),
            timeout=float(req_timeout),
        )

        # Attach X-Timing per-stage header and log timing
        timing = getattr(result, "_timing", None) or {}
        if timing:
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
            t_ms = timing.get("total_ms", 0.0)
            timing_header = (
                f"normalise={norm_ms:.1f}ms, entity={ent_ms:.1f}ms, route={r_ms:.1f}ms, "
                f"retrieve={ret_ms:.1f}ms, vector_search={vec_ms:.1f}ms, keyword_search={kw_ms:.1f}ms, "
                f"rerank={rr_ms:.1f}ms, sql={s_ms:.1f}ms, compose={comp_ms:.1f}ms, "
                f"llm={m_ms:.1f}ms, validate={v_ms:.1f}ms, fallback={fb_ms:.1f}ms, "
                f"routing={r_ms:.1f}ms, retrieval={ret_ms:.1f}ms, model={m_ms:.1f}ms, "
                f"validation={v_ms:.1f}ms, refusal={fb_ms:.1f}ms, total={t_ms:.1f}ms"
            )
        else:
            timing_header = (
                "normalise=0.0ms, entity=0.0ms, route=0.0ms, retrieve=0.0ms, vector_search=0.0ms, "
                "keyword_search=0.0ms, rerank=0.0ms, sql=0.0ms, compose=0.0ms, llm=0.0ms, "
                "validate=0.0ms, fallback=0.0ms, routing=0.0ms, retrieval=0.0ms, model=0.0ms, "
                "validation=0.0ms, refusal=0.0ms, total=0.0ms"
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
            logger.info("[%s] Refusal reason set: %s", request_id, refusal_reason)

        # STEP REFUSALS Requirement 2: Expose dynamic closest topics
        closest_topics = getattr(result, "_closest_topics", None) or getattr(result, "closest_topics", None)
        if closest_topics:
            response.headers["X-Closest-Topics"] = "; ".join(closest_topics)

        # Set degraded header if operating in degraded mode
        if getattr(result, "query_type", None) == "DEGRADED_MODE" or "degraded mode" in result.answer.lower():
            response.headers["X-Degraded"] = "llm_unavailable"

        # Track cold start time on first answer
        global _TIME_TO_FIRST_ANSWER
        if _TIME_TO_FIRST_ANSWER is None:
            with _COLD_START_LOCK:
                if _TIME_TO_FIRST_ANSWER is None:
                    import time
                    try:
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
        logger.info("[%s] Client disconnected mid-request; pipeline cancelled cleanly.", request_id)
        raise
    finally:
        if acquired:
            semaphore.release()
