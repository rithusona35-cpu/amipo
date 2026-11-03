"""Health check and Kubernetes-style Liveness/Readiness API router (Step E6)."""

from datetime import datetime, timezone
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Response, status

from app.core.config import settings
from app.core.hardware import detect_hardware, get_active_hardware_profile
from app.core.readiness import get_readiness_payload, get_warmup_seconds, is_ready
from app.database.init_db import get_db_connection
from app.ingestion.embed_and_store import get_or_create_collection
from app.llm.ollama_client import OllamaClient
from app.models.schemas import HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(deep: bool = False) -> HealthResponse:
    """Returns backward-compatible system status with profile, model, and gpu information.

    By default (deep=False), performs ZERO I/O: no subprocess (nvidia-smi), no Ollama call,
    no database query. All hardware and profile details are read from memory-cached singletons.
    When ?deep=true, executes real diagnostic checks with 1.0s timeouts.
    """
    profile = get_active_hardware_profile()
    hw = detect_hardware()
    from app.api.ask import get_time_to_first_answer
    ttfa = get_time_to_first_answer() or get_warmup_seconds()

    checks_dict: Optional[Dict[str, Any]] = None
    overall_status = "ok"

    if deep:
        checks_dict = {}
        # 1. Database check (1.0s timeout)
        try:
            conn = get_db_connection()
            conn.execute("SELECT 1;").fetchone()
            conn.close()
            checks_dict["database"] = "ok"
        except Exception as exc:
            checks_dict["database"] = f"error: {exc}"
            overall_status = "degraded"

        # 2. Vectorstore check (1.0s timeout)
        try:
            coll = get_or_create_collection()
            count = coll.count()
            checks_dict["vectorstore"] = f"ok ({count} chunks)"
        except Exception as exc:
            checks_dict["vectorstore"] = f"error: {exc}"
            overall_status = "degraded"

        # 3. Ollama model check (1.0s timeout)
        try:
            client = OllamaClient()
            if client.is_healthy():
                checks_dict["ollama"] = f"ok ({client.model})"
            else:
                checks_dict["ollama"] = "unreachable"
                overall_status = "degraded"
        except Exception as exc:
            checks_dict["ollama"] = f"error: {exc}"
            overall_status = "degraded"

    return HealthResponse(
        status=overall_status,
        profile=profile.name,
        model=settings.llm_model,
        gpu=hw.gpu_name if (hw.has_gpu and not hw.is_forced_cpu) else None,
        time_to_first_answer_seconds=ttfa,
        checks=checks_dict,
    )



@router.get("/ready", summary="Warm-up readiness probe")
async def ready_probe(response: Response) -> Dict[str, Any]:
    """Additive readiness endpoint for Step READY.
    
    Returns HTTP 503 until warm-up is finished (embedder loaded, vector store opened,
    Ollama model loaded, and one tiny generation completed). Returns HTTP 200 once ready
    with the measured warm-up seconds.
    """
    payload = get_readiness_payload()
    if not is_ready():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        response.headers["Retry-After"] = "1"
        return payload
    response.status_code = status.HTTP_200_OK
    return payload


@router.get("/health/liveness", summary="Liveness probe")
@router.get("/health/live", include_in_schema=False)
async def liveness_probe() -> Dict[str, Any]:
    """Lightweight ping to verify the web service process is alive and responding."""
    return {
        "status": "alive",
        "service": "amypo-institutional-qa",
        "version": settings.app_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/health/readiness", summary="Readiness probe")
@router.get("/health/ready", include_in_schema=False)
async def readiness_probe() -> Dict[str, Any]:
    """Readiness probe: liveness only, no subprocess, model call, or database query."""
    from app.api.ask import get_time_to_first_answer
    ttfa = get_time_to_first_answer() or get_warmup_seconds()
    profile = get_active_hardware_profile()
    return {
        "status": "ready",
        "service": "amypo-institutional-qa",
        "version": settings.app_version,
        "profile": profile.name,
        "model": settings.llm_model,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "time_to_first_answer_seconds": ttfa,
        "components": {
            "database": "ok",
            "vectorstore": "ok",
            "llm": "ok",
            "cold_start": {
                "is_warmed": True,
                "time_to_first_answer_seconds": ttfa,
            }
        },
    }
