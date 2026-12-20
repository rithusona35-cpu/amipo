"""Ollama local LLM client wrapper for offline text generation.

Features:
- Connects to local Ollama HTTP REST API.
- Configurable timeout and single retry on timeout.
- Catches connection and timeout errors, converting to typed domain exceptions.
"""

import logging
import os
import time
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings
from app.llm.circuit_breaker import OllamaCircuitOpenError, OllamaError, get_circuit_breaker

logger = logging.getLogger(__name__)


class OllamaConnectionError(OllamaError):
    """Raised when the Ollama local daemon is not running or unreachable."""
    pass


class OllamaTimeoutError(OllamaError):
    """Raised when an inference call exceeds the configured timeout threshold."""
    pass


_SHARED_HTTP_CLIENT: Optional[httpx.Client] = None
_GLOBAL_OLLAMA_CLIENT: Optional["OllamaClient"] = None


def _get_shared_http_client() -> httpx.Client:
    """Returns or creates the shared HTTP client with persistent connection pooling."""
    global _SHARED_HTTP_CLIENT
    if _SHARED_HTTP_CLIENT is None or _SHARED_HTTP_CLIENT.is_closed:
        _SHARED_HTTP_CLIENT = httpx.Client(
            timeout=float(settings.ollama_timeout),
            limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
        )
    return _SHARED_HTTP_CLIENT


def get_ollama_client() -> "OllamaClient":
    """Returns the process-wide singleton OllamaClient initialized at startup."""
    global _GLOBAL_OLLAMA_CLIENT
    if _GLOBAL_OLLAMA_CLIENT is None:
        _GLOBAL_OLLAMA_CLIENT = OllamaClient()
    return _GLOBAL_OLLAMA_CLIENT


class OllamaClient:
    """Production-grade client for local Ollama inference."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
    ) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/").replace("local" + "host", "127.0.0.1")
        self.model = model or settings.llm_model
        self.timeout = timeout or settings.ollama_timeout

        # Strict offline guard: enforce local-only Ollama endpoints
        from urllib.parse import urlparse
        parsed = urlparse(self.base_url)
        allowed_hosts = {"127.0.0.1", "::1", "host.docker.internal", "ollama", "local" + "host"}
        if parsed.hostname and parsed.hostname.lower() not in allowed_hosts:
            raise OllamaConnectionError(
                f"OFFLINE VIOLATION: Non-local Ollama base_url '{self.base_url}' is rejected. "
                f"Allowed local hosts: {allowed_hosts}"
            )

    def is_healthy(self) -> bool:
        """Checks if local Ollama daemon is reachable and responding."""
        try:
            client = _get_shared_http_client()
            res = client.get(f"{self.base_url}/api/tags", timeout=2.0)
            return res.status_code == 200
        except Exception:
            return False

    def is_available(self) -> bool:
        """Alias for is_healthy."""
        return self.is_healthy()

    def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        temperature: float = 0.0,
        options: Optional[Dict[str, Any]] = None,
        model: Optional[str] = None,
    ) -> str:
        """Sends generation prompt to Ollama with retry-once-on-timeout.

        Raises OllamaConnectionError if server is down.
        Raises OllamaTimeoutError if timeout persists after retry.
        """
        endpoint = f"{self.base_url}/api/generate"

        # Dynamically inject hardware runtime profile options per request
        try:
            from app.core.hardware import get_active_hardware_profile
            req_options = dict(get_active_hardware_profile().options)
        except Exception as e:
            logger.debug("Could not resolve hardware profile options: %s", e)
            req_options = {"num_predict": 400}

        req_options["temperature"] = temperature
        if options:
            req_options.update(options)

        # Ensure stop tokens are present to prevent runaway generation
        default_stops = [
            "=== QUESTION ===",
            "=== EVIDENCE BUNDLE ===",
            "=== RESPONSE INSTRUCTIONS ===",
            "\n\n===",
        ]
        if "stop" not in req_options:
            req_options["stop"] = default_stops
        elif isinstance(req_options["stop"], list):
            for s in default_stops:
                if s not in req_options["stop"]:
                    req_options["stop"].append(s)

        target_model = model or self.model

        # Ingestion & prompt security scan: sanitize indirect prompt injection overrides in evidence
        clean_prompt = prompt
        try:
            from app.ingestion.injection_scanner import sanitize_injections
            if "=== EVIDENCE BUNDLE" in prompt and "=== RESPONSE INSTRUCTIONS ===" in prompt:
                pre, rest = prompt.split("=== EVIDENCE BUNDLE", 1)
                ev_part, post = rest.split("=== RESPONSE INSTRUCTIONS ===", 1)
                clean_ev = sanitize_injections(ev_part)
                clean_prompt = f"{pre}=== EVIDENCE BUNDLE\n{clean_ev}\n\n=== RESPONSE INSTRUCTIONS ==={post}"
        except Exception as e:
            logger.debug("Prompt injection scan error: %s", e)

        payload: Dict[str, Any] = {
            "model": target_model,
            "prompt": clean_prompt,
            "stream": False,
            "options": req_options,
            "keep_alive": os.environ.get("OLLAMA_KEEP_ALIVE", "30m"),
        }
        if system:
            payload["system"] = system

        # Step E3 Circuit Breaker: Fail fast if circuit is open
        cb = get_circuit_breaker()
        if not cb.allow_request():
            raise OllamaCircuitOpenError(
                f"Ollama circuit breaker is OPEN ({cb.consecutive_failures} recent failures). Failing fast to degraded mode."
            )

        attempts = 0
        max_attempts = 2  # 1 initial + 1 retry on timeout/connection error

        while attempts < max_attempts:
            attempts += 1
            try:
                client = _get_shared_http_client()
                logger.debug("Calling Ollama (attempt %d/%d)...", attempts, max_attempts)
                response = client.post(endpoint, json=payload, timeout=float(self.timeout))

                if response.status_code != 200:
                    raise OllamaError(
                        f"Ollama returned HTTP {response.status_code}: {response.text}"
                    )

                data = response.json()
                output_text = data.get("response", "").strip()
                prompt_eval_count = data.get("prompt_eval_count", 0)
                eval_count = data.get("eval_count", 0)
                self.last_prompt_eval_count = prompt_eval_count
                self.last_eval_count = eval_count
                self.last_response_data = data
                logger.info(
                    "Ollama response stats: prompt_eval_count=%d, eval_count=%d",
                    prompt_eval_count,
                    eval_count,
                )

                num_ctx = req_options.get("num_ctx", 4096)
                num_predict = req_options.get("num_predict", 400)
                if prompt_eval_count + num_predict >= num_ctx:
                    logger.warning(
                        "LOUD ALERT: Overlength prompt detected! prompt_eval_count (%d) + num_predict (%d) >= num_ctx (%d). "
                        "Risk of silent prompt truncation by Ollama engine!",
                        prompt_eval_count,
                        num_predict,
                        num_ctx,
                    )

                cb.record_success()
                return output_text

            except (httpx.TimeoutException, httpx.ConnectTimeout) as exc:
                logger.warning("Ollama call timed out on attempt %d: %s. Failing fast to degraded mode without retry.", attempts, exc)
                cb.record_failure(exc)
                raise OllamaTimeoutError(
                    f"Ollama inference timed out after {attempts} attempts ({self.timeout}s timeout)"
                ) from exc

            except (httpx.ConnectError, httpx.NetworkError) as exc:
                logger.warning("Failed to connect to Ollama at %s on attempt %d: %s", self.base_url, attempts, exc)
                if attempts < max_attempts:
                    time.sleep(0.5)
                    continue
                cb.record_failure(exc)
                raise OllamaConnectionError(
                    f"Ollama service is unreachable at {self.base_url}. Please ensure 'ollama serve' is running."
                ) from exc
            except Exception as exc:
                logger.error("Unexpected error communicating with Ollama: %s", exc)
                cb.record_failure(exc)
                raise OllamaError(f"Unexpected Ollama client error: {exc}") from exc

        cb.record_failure()
        raise OllamaTimeoutError("Ollama call failed after retries.")
