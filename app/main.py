"""FastAPI Application entrypoint for Local Database Question-Answering System (Step E6).

Features:
- Versioned API base path: /api/v1
- Lifespan management with graceful warm-up and shutdown cleanup
- Request ID tracing middleware (X-Request-ID propagation)
- Configurable CORS (restrictive default or environment-driven)
- Configurable log level and format (Standard Text or Structured JSON)
- Optional local Service Token authentication (off by default, zero external keys)
- Centralized exception handlers preventing leaked stack traces
- Standardized Pydantic endpoints (/api/v1/health, /api/v1/ask, /api/v1/admin, /api/v1/feedback)
"""

from contextlib import asynccontextmanager
import json
import logging
import os
import re
import secrets
import time
from typing import AsyncGenerator
import uuid

# Enforce offline defaults and disable telemetry at application entrypoint
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from pathlib import Path
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.admin import router as admin_router
from app.api.ask import router as ask_router
from app.api.auth import router as auth_router
from app.api.feedback import router as feedback_router
from app.api.health import router as health_router
from app.core.config import settings
from app.llm.ollama_client import (
    OllamaCircuitOpenError,
    OllamaConnectionError,
    OllamaError,
    OllamaTimeoutError,
)


class JsonFormatter(logging.Formatter):
    """Formats log records as structured, single-line JSON for log aggregators."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if hasattr(record, "request_id"):
            log_obj["request_id"] = record.request_id
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_obj)


def configure_logging():
    """Configures application logging level and output format (Text vs JSON)."""
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    handler = logging.StreamHandler()
    if settings.log_format == "json":
        handler.setFormatter(JsonFormatter(datefmt="%Y-%m-%dT%H:%M:%S%z"))
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] [%(name)s] %(message)s")
        )

    # Avoid duplicate handlers across reloads
    root_logger.handlers = [handler]


configure_logging()
logger = logging.getLogger("app.main")
STARTUP_TIME = time.time()

# Section 14 Requirement 7: Hardware is detected once at startup and cached.
from app.core.hardware import detect_hardware
detect_hardware()


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Generates and traces request IDs across HTTP request lifecycles."""

    async def dispatch(self, request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or request.headers.get("x-request-id") or uuid.uuid4().hex[:8]
        request.state.request_id = req_id

        start_time = time.perf_counter()
        logger.info("[%s] HTTP %s %s started", req_id, request.method, request.url.path)

        response = await call_next(request)

        duration = (time.perf_counter() - start_time) * 1000.0
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Request-Id"] = req_id
        response.headers["X-Latency-Ms"] = f"{duration:.1f}"

        # Make X-Timing honest: middleware measures whole request (start of handler to response written) and reports it as total
        timing_hdr = response.headers.get("X-Timing")
        if timing_hdr:
            response.headers["X-Timing"] = re.sub(r"total=[\d\.]+ms", f"total={duration:.1f}ms", timing_hdr)
        elif request.url.path.startswith("/api/v1/health"):
            response.headers["X-Timing"] = f"health={duration:.1f}ms, total={duration:.1f}ms"
            response.headers.setdefault("X-Query-Type", "HEALTH_CHECK")
            response.headers.setdefault("X-Intent", "health")
        elif request.url.path.startswith("/api/v1/ready") or request.url.path == "/ready":
            response.headers["X-Timing"] = f"ready={duration:.1f}ms, total={duration:.1f}ms"
            response.headers.setdefault("X-Query-Type", "READINESS_CHECK")
            response.headers.setdefault("X-Intent", "ready")

        response.headers.setdefault("X-Query-Type", "UNKNOWN")
        response.headers.setdefault("X-Intent", "general")

        logger.info(
            "[%s] HTTP %s %s finished with status %d (%.2fms)",
            req_id,
            request.method,
            request.url.path,
            response.status_code,
            duration,
        )
        return response


class ServiceTokenMiddleware(BaseHTTPMiddleware):
    """Enforces optional bearer / service token if configured via SERVICE_TOKEN.
    
    Default is OFF (local-only, zero external keys). If enabled by administrator,
    validates Authorization: Bearer <token> or X-Service-Token header.
    """

    async def dispatch(self, request: Request, call_next):
        token = settings.service_token
        if not token:
            # Service token authentication is disabled (local-only default)
            return await call_next(request)

        # Allow unauthenticated health probes, OpenAPI docs, and CORS preflight
        path = request.url.path
        if (
            path.startswith("/api/v1/health")
            or path in ("/api/v1/ready", "/ready", "/docs", "/redoc", "/openapi.json", "/favicon.ico")
            or request.method == "OPTIONS"
        ):
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        svc_header = request.headers.get("X-Service-Token", "")

        bearer_token = (
            auth_header[7:].strip()
            if auth_header.lower().startswith("bearer ")
            else auth_header.strip()
        )
        svc_tok = svc_header.strip()

        is_service_valid = bool(
            svc_tok and secrets.compare_digest(svc_tok.encode("utf-8"), token.encode("utf-8"))
        )
        if not is_service_valid:
            if svc_tok:
                # An explicit X-Service-Token was provided and did not match SERVICE_TOKEN
                req_id = getattr(request.state, "request_id", "unknown")
                logger.warning("[%s] Unauthorized service request: invalid X-Service-Token", req_id)
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={"detail": "Unauthorized: Invalid or missing service token."},
                    headers={"X-Request-ID": req_id, "WWW-Authenticate": "Bearer"},
                )
            bearer_valid = bool(
                bearer_token
                and secrets.compare_digest(bearer_token.encode("utf-8"), token.encode("utf-8"))
            )
            if not bearer_valid:
                from app.core.auth import verify_offline_token
                if bearer_token and verify_offline_token(bearer_token):
                    return await call_next(request)
                req_id = getattr(request.state, "request_id", "unknown")
                logger.warning("[%s] Unauthorized service request: missing or invalid service token", req_id)
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={"detail": "Unauthorized: Invalid or missing service token."},
                    headers={"X-Request-ID": req_id, "WWW-Authenticate": "Bearer"},
                )

        return await call_next(request)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and graceful shutdown lifecycle handler."""
    t_startup_0 = time.perf_counter()
    from app.core.hardware import detect_hardware, get_active_hardware_profile
    from app.core.readiness import (
        reset_readiness,
        set_component_status,
        mark_warmup_complete,
        mark_warmup_failed,
    )
    reset_readiness()

    # 1. Hardware detection (cached for lifetime of process)
    t_hw_0 = time.perf_counter()
    hw = detect_hardware()
    profile = get_active_hardware_profile()
    t_hw = (time.perf_counter() - t_hw_0) * 1000.0
    logger.info(
        "Local Institutional Database QA System starting up [Profile: %s] "
        "(RAM: %.2f GB available / %.2f GB total, CPU cores: %d, GPU: %s [VRAM: %.2f GB])",
        profile.name,
        hw.available_ram_gb,
        hw.total_ram_gb,
        hw.cpu_physical_cores,
        hw.gpu_name or "None",
        hw.gpu_vram_gb,
    )
    logger.info(
        "Storage locations verified: SQLite database at '%s', Vector store (ChromaDB) at '%s'",
        settings.db_path.resolve(),
        settings.vectorstore_path.resolve(),
    )

    # Step F9: Startup self-check: validate views, mapping, embedder, vectorstore, model
    try:
        from app.core.startup_check import run_startup_self_check
        run_startup_self_check(fail_fast=True, print_report=True)
    except Exception as check_err:
        logger.error("Startup self-check validation failed: %s", check_err)
        raise

    # Warm-up: Load model & embedder once, keep model resident in Ollama
    t_emb = 0.0
    t_vec = 0.0
    t_bm25 = 0.0
    t_db = 0.0
    t_llm = 0.0
    t_cap = 0.0
    try:
        from app.core.orchestrator import get_cached_bm25_index
        from app.ingestion.embed_and_store import get_embedding_model, get_or_create_collection
        from app.llm.ollama_client import get_ollama_client

        logger.info("Executing system warm-up...")
        # 1. Warm embedder (SentenceTransformer)
        t_emb_0 = time.perf_counter()
        embedder = get_embedding_model()
        embedder.encode(["warmup query"], normalize_embeddings=True, show_progress_bar=False)
        t_emb = (time.perf_counter() - t_emb_0) * 1000.0
        set_component_status("embedder", "ok")
        logger.info("SentenceTransformer embedding model warmed (%.1fms).", t_emb)

        # 2. Open persistent Chroma collection
        t_vec_0 = time.perf_counter()
        get_or_create_collection()
        t_vec = (time.perf_counter() - t_vec_0) * 1000.0
        set_component_status("vectorstore", "ok")
        logger.info("ChromaDB vector store connection opened (%.1fms).", t_vec)

        # 3. Warm in-memory BM25 index
        t_bm25_0 = time.perf_counter()
        get_cached_bm25_index()
        t_bm25 = (time.perf_counter() - t_bm25_0) * 1000.0
        logger.info("In-memory BM25 sparse index warmed (%.1fms).", t_bm25)

        # 4. Warm database connection pool
        t_db_0 = time.perf_counter()
        from app.database.init_db import get_db_connection
        db_conn = get_db_connection()
        db_conn.execute("SELECT 1;").fetchone()
        db_conn.close()
        t_db = (time.perf_counter() - t_db_0) * 1000.0
        set_component_status("database", "ok")
        logger.info("Database connection verified and warmed (%.1fms).", t_db)

        # 5. Warm Ollama LLM model asynchronously so HTTP socket binds rapidly without blocking /api/v1/health
        t_llm_0 = time.perf_counter()
        ollama_client = get_ollama_client()
        if ollama_client.is_available():
            set_component_status("ollama", f"warming ({ollama_client.model})")
            import threading

            def _bg_ollama_warmup() -> None:
                try:
                    ollama_client.generate(prompt="ping", options={"num_predict": 1})
                    set_component_status("ollama", f"ok ({ollama_client.model})")
                    from app.api.ask import set_time_to_first_answer
                    set_time_to_first_answer(round(time.perf_counter() - t_startup_0, 2))
                    logger.info("Ollama model '%s' loaded and resident (keep_alive: 30m).", ollama_client.model)
                except Exception as e:
                    set_component_status("ollama", f"warmup_error: {e}")
                    logger.warning("Ollama warm-up query failed (non-fatal): %s", e)

            threading.Thread(target=_bg_ollama_warmup, name="ollama-warmup", daemon=True).start()
        else:
            set_component_status("ollama", "unreachable")
            logger.warning("Ollama daemon is not reachable during startup warm-up.")
        t_llm = (time.perf_counter() - t_llm_0) * 1000.0

        # 6. Warm CapabilityCatalog & Topic Embeddings
        t_cap_0 = time.perf_counter()
        from app.core.capabilities import get_capability_catalog, warm_topic_embeddings
        get_capability_catalog()
        warm_topic_embeddings()
        t_cap = (time.perf_counter() - t_cap_0) * 1000.0
        logger.info("CapabilityCatalog built and warmed from domain glossary (%.1fms).", t_cap)

        # 7. Warm EntityRegistry from canonical views
        t_ent_0 = time.perf_counter()
        from app.core.entities import get_entity_registry
        get_entity_registry(force_reload=True)
        t_ent = (time.perf_counter() - t_ent_0) * 1000.0
        logger.info("EntityRegistry loaded and warmed from canonical views (%.1fms).", t_ent)

        # 8. Initialize async query log worker and warm query routing
        try:
            from app.core.privacy import init_runtime_query_log_table, start_query_log_worker
            init_runtime_query_log_table()
            start_query_log_worker()
            from app.core.router import route_query
            route_query("warmup router")
            logger.info("Async query log worker and router initialized and warmed.")
        except Exception as ql_err:
            logger.debug("Query log worker / router warmup non-fatal issue: %s", ql_err)

        t_total_startup = (time.perf_counter() - t_startup_0) * 1000.0
        mark_warmup_complete(t_total_startup / 1000.0)
        logger.info(
            "Startup costs: hardware=%.1fms, embedder=%.1fms, vector_store=%.1fms, bm25=%.1fms, db_pool=%.1fms, model_load=%.1fms, capabilities=%.1fms, entities=%.1fms, total=%.1fms",
            t_hw, t_emb, t_vec, t_bm25, t_db, t_llm, t_cap, t_ent, t_total_startup,
        )
        logger.info("System warm-up completed successfully.")
    except Exception as exc:
        mark_warmup_failed(str(exc))
        logger.warning("Warm-up encountered error (non-fatal): %s", exc)

    yield

    # Graceful Shutdown
    logger.info("Local Institutional Database QA System beginning graceful shutdown...")
    try:
        from app.core.cache import get_question_cache
        get_question_cache().clear()
        logger.info("Query cache cleared.")
    except Exception as exc:
        logger.warning("Error clearing cache during shutdown: %s", exc)
    try:
        from app.core.privacy import flush_runtime_query_log
        flush_runtime_query_log(timeout=2.0)
        logger.info("Runtime query log flushed to disk.")
    except Exception as exc:
        logger.warning("Error flushing query log during shutdown: %s", exc)
    logger.info("Graceful shutdown completed. Service stopped.")


app = FastAPI(
    title="Local Institutional Database Question-Answering System",
    description="Offline question answering over institutional databases and documents for AMYPO platform.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)

# 0. Self-hosted offline documentation static assets (Zero CDN / WAN dependencies)
STATIC_DIR = Path(__file__).resolve().parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/docs", include_in_schema=False)
async def custom_swagger_ui_html():
    return get_swagger_ui_html(
        openapi_url=app.openapi_url or "/openapi.json",
        title=app.title + " - Swagger UI",
        oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
        swagger_js_url="/static/swagger-ui/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger-ui/swagger-ui.css",
        swagger_favicon_url="/static/favicon.png",
    )


@app.get("/redoc", include_in_schema=False)
async def custom_redoc_html():
    return get_redoc_html(
        openapi_url=app.openapi_url or "/openapi.json",
        title=app.title + " - ReDoc",
        redoc_js_url="/static/redoc/redoc.standalone.js",
        redoc_favicon_url="/static/favicon.png",
        with_google_fonts=False,
    )


@app.get("/openapi.yaml", include_in_schema=False)
async def get_openapi_yaml():
    yaml_path = Path(__file__).resolve().parent.parent / "openapi.yaml"
    if yaml_path.exists():
        return FileResponse(str(yaml_path), media_type="text/yaml")
    return JSONResponse(status_code=404, content={"detail": "openapi.yaml not found"})


@app.get("/ready", include_in_schema=False)
async def root_ready():
    from app.core.readiness import get_readiness_payload, is_ready
    payload = get_readiness_payload()
    if not is_ready():
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload, headers={"Retry-After": "1"})
    return JSONResponse(status_code=status.HTTP_200_OK, content=payload)


# 1. Attach Request Context Middleware
app.add_middleware(RequestContextMiddleware)

# 2. Attach Optional Service Token Middleware
app.add_middleware(ServiceTokenMiddleware)

# 3. Attach Configurable CORS Middleware (Restrictive default)
cors_origins = settings.cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "Retry-After", "X-Degraded", "X-Refusal-Reason", "X-Timing", "X-Closest-Topics", "X-Query-Type", "X-Intent", "X-Latency-Ms"],
)


# Centralized Exception Handlers (Preventing leaked stack traces)
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    req_id = getattr(request.state, "request_id", "unknown")
    logger.warning("[%s] Request validation error: %s", req_id, exc)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Invalid request payload. Please verify input fields."},
        headers={"X-Request-ID": req_id},
    )


@app.exception_handler(OllamaConnectionError)
async def ollama_connection_handler(request: Request, exc: OllamaConnectionError) -> JSONResponse:
    req_id = getattr(request.state, "request_id", "unknown")
    logger.error("[%s] Ollama connection failure: %s", req_id, exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Local LLM service is unreachable. Please verify Ollama is active."},
        headers={"X-Request-ID": req_id},
    )


@app.exception_handler(OllamaTimeoutError)
async def ollama_timeout_handler(request: Request, exc: OllamaTimeoutError) -> JSONResponse:
    req_id = getattr(request.state, "request_id", "unknown")
    logger.error("[%s] Ollama timeout: %s", req_id, exc)
    return JSONResponse(
        status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        content={"detail": "Inference request timed out on the local model server."},
        headers={"X-Request-ID": req_id},
    )


@app.exception_handler(OllamaCircuitOpenError)
async def ollama_circuit_open_handler(request: Request, exc: OllamaCircuitOpenError) -> JSONResponse:
    req_id = getattr(request.state, "request_id", "unknown")
    logger.warning("[%s] Ollama circuit breaker is OPEN: %s", req_id, exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Local LLM service is currently experiencing repeated failures (circuit open). Please retry shortly."},
        headers={"X-Request-ID": req_id, "Retry-After": "15"},
    )


@app.exception_handler(OllamaError)
async def ollama_error_handler(request: Request, exc: OllamaError) -> JSONResponse:
    req_id = getattr(request.state, "request_id", "unknown")
    logger.error("[%s] Ollama generic error: %s", req_id, exc)
    return JSONResponse(
        status_code=status.HTTP_502_BAD_GATEWAY,
        content={"detail": "Model inference error occurred while processing the request."},
        headers={"X-Request-ID": req_id},
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    req_id = getattr(request.state, "request_id", "unknown")
    logger.exception("[%s] Unhandled exception occurred: %s", req_id, exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal server error occurred while processing the request."},
        headers={"X-Request-ID": req_id},
    )


# Register API v1 routes
app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(ask_router, prefix="/api/v1")
app.include_router(feedback_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/v1")
