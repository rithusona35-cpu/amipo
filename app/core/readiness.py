"""Readiness state tracking and warm-up instrumentation (Step READY).

Tracks system warm-up stages (database pool, embedder model, Chroma vector store,
Ollama model residency, and pre-computed capabilities).
Serves GET /api/v1/ready with HTTP 503 during warm-up and HTTP 200 once ready.
"""

import logging
import time
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_WARMUP_START_TIME: float = time.time()
_IS_WARMED_UP: bool = False
_WARMUP_SECONDS: Optional[float] = None
_WARMUP_ERROR: Optional[str] = None

_COMPONENTS_STATUS: Dict[str, str] = {
    "database": "pending",
    "embedder": "pending",
    "vectorstore": "pending",
    "ollama": "pending",
}


def reset_readiness() -> None:
    """Resets readiness state to pending at startup."""
    global _WARMUP_START_TIME, _IS_WARMED_UP, _WARMUP_SECONDS, _WARMUP_ERROR, _COMPONENTS_STATUS
    _WARMUP_START_TIME = time.time()
    _IS_WARMED_UP = False
    _WARMUP_SECONDS = None
    _WARMUP_ERROR = None
    _COMPONENTS_STATUS = {
        "database": "pending",
        "embedder": "pending",
        "vectorstore": "pending",
        "ollama": "pending",
    }


def set_component_status(component: str, status: str) -> None:
    """Updates status for a specific warm-up component."""
    global _COMPONENTS_STATUS
    _COMPONENTS_STATUS[component] = status
    logger.debug("Component '%s' warm-up status: %s", component, status)


def mark_warmup_complete(warmup_seconds: float) -> None:
    """Marks warm-up complete with total elapsed seconds."""
    global _IS_WARMED_UP, _WARMUP_SECONDS
    _IS_WARMED_UP = True
    _WARMUP_SECONDS = round(warmup_seconds, 2)
    logger.info("System warm-up marked COMPLETE in %.2fs. Ready to serve.", _WARMUP_SECONDS)


def mark_warmup_failed(error_message: str) -> None:
    """Marks warm-up failed with error details."""
    global _IS_WARMED_UP, _WARMUP_ERROR
    _IS_WARMED_UP = False
    _WARMUP_ERROR = error_message
    logger.error("System warm-up FAILED: %s", error_message)


def is_ready() -> bool:
    """Returns True if all warm-up steps completed successfully."""
    return _IS_WARMED_UP


def get_warmup_seconds() -> Optional[float]:
    """Returns measured warm-up time in seconds."""
    return _WARMUP_SECONDS


def get_readiness_payload() -> Dict[str, Any]:
    """Generates structured payload for /ready endpoint."""
    elapsed = round(time.time() - _WARMUP_START_TIME, 2)
    if is_ready():
        return {
            "status": "ready",
            "ready": True,
            "warmup_seconds": _WARMUP_SECONDS,
            "components": dict(_COMPONENTS_STATUS),
        }
    return {
        "status": "warming_up",
        "ready": False,
        "elapsed_seconds": elapsed,
        "components": dict(_COMPONENTS_STATUS),
        "detail": _WARMUP_ERROR or "System warm-up in progress...",
    }
