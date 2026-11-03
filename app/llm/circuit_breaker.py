"""Circuit breaker implementation for local Ollama LLM requests.

Prevents thundering herd problems, cascade timeouts, and hung requests
when the local LLM server is unresponsive, slow, or crashed.
"""

from enum import Enum
import logging
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)


class CircuitState(str, Enum):
    """Operational states of the circuit breaker."""
    CLOSED = "CLOSED"        # Normal operation: requests pass through
    OPEN = "OPEN"            # Tripped: requests fail fast without calling LLM
    HALF_OPEN = "HALF_OPEN"  # Testing: allow single probe request to check recovery


class OllamaError(Exception):
    """Base exception for Ollama interactions."""
    pass


class OllamaCircuitOpenError(OllamaError):
    """Raised when request is rejected because the circuit breaker is OPEN."""
    pass


class CircuitBreaker:
    """Thread-safe circuit breaker with failure threshold and recovery cool-down."""

    def __init__(
        self,
        failure_threshold: int = 2,
        recovery_timeout: float = 15.0,
        name: str = "ollama_llm",
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.name = name
        self._lock = threading.Lock()
        self._consecutive_failures = 0
        self._last_failure_time = 0.0
        self._state = CircuitState.CLOSED

    @property
    def state(self) -> CircuitState:
        with self._lock:
            return self._state

    @property
    def consecutive_failures(self) -> int:
        with self._lock:
            return self._consecutive_failures

    def allow_request(self) -> bool:
        """Determines if a request should be permitted or fail fast."""
        with self._lock:
            now = time.time()
            if self._state == CircuitState.CLOSED:
                return True

            if self._state == CircuitState.OPEN:
                if (now - self._last_failure_time) >= self.recovery_timeout:
                    logger.info(
                        "[%s] Recovery timeout (%.1fs) elapsed. Transitioning from OPEN to HALF_OPEN probe.",
                        self.name,
                        self.recovery_timeout,
                    )
                    self._state = CircuitState.HALF_OPEN
                    return True
                return False

            if self._state == CircuitState.HALF_OPEN:
                # Probe in progress; allow request
                return True

            return True

    def record_success(self) -> None:
        """Records a successful request, closing the circuit if it was open or probing."""
        with self._lock:
            if self._state != CircuitState.CLOSED:
                logger.info(
                    "[%s] Probe succeeded. Circuit breaker reset to CLOSED (consecutive_failures=0).",
                    self.name,
                )
            self._state = CircuitState.CLOSED
            self._consecutive_failures = 0

    def record_failure(self, error: Optional[Exception] = None) -> None:
        """Records a failure. Trips to OPEN if failure threshold is reached."""
        with self._lock:
            self._consecutive_failures += 1
            self._last_failure_time = time.time()
            err_msg = f": {error}" if error else ""

            if self._state == CircuitState.HALF_OPEN:
                logger.warning(
                    "[%s] Probe request failed%s. Re-tripping circuit to OPEN for %.1fs.",
                    self.name,
                    err_msg,
                    self.recovery_timeout,
                )
                self._state = CircuitState.OPEN
            elif self._consecutive_failures >= self.failure_threshold:
                if self._state != CircuitState.OPEN:
                    logger.warning(
                        "[%s] Failure threshold reached (%d/%d)%s. Tripping circuit to OPEN for %.1fs.",
                        self.name,
                        self._consecutive_failures,
                        self.failure_threshold,
                        err_msg,
                        self.recovery_timeout,
                    )
                self._state = CircuitState.OPEN

    def reset(self) -> None:
        """Manually resets circuit breaker to CLOSED state."""
        with self._lock:
            self._state = CircuitState.CLOSED
            self._consecutive_failures = 0
            self._last_failure_time = 0.0


_GLOBAL_CIRCUIT_BREAKER: Optional[CircuitBreaker] = None
_CB_LOCK = threading.Lock()


def get_circuit_breaker() -> CircuitBreaker:
    """Returns singleton circuit breaker for Ollama LLM."""
    global _GLOBAL_CIRCUIT_BREAKER
    with _CB_LOCK:
        if _GLOBAL_CIRCUIT_BREAKER is None:
            try:
                from app.core.config import settings
                thresh = settings.circuit_breaker_threshold
                cooldown = settings.circuit_breaker_cooldown
            except Exception:
                thresh = 3
                cooldown = 15.0

            _GLOBAL_CIRCUIT_BREAKER = CircuitBreaker(
                failure_threshold=thresh,
                recovery_timeout=cooldown,
                name="ollama_llm",
            )
        return _GLOBAL_CIRCUIT_BREAKER

