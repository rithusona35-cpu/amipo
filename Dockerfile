# ==============================================================================
# Multi-stage Dockerfile for Institutional QA System (Step PACKAGE)
# ==============================================================================
# 1. Builder Stage: Pinned dependency compilation & virtualenv packaging
# 2. Runtime-Base Stage: Slim base, non-root user (appuser:1000), healthcheck tools
# 3. Backend Stage: FastAPI service (port 8000)
# 4. UI Stage: Streamlit service (port 8501)
# ==============================================================================

# ------------------------------------------------------------------------------
# Stage 1: Dependency Builder
# ------------------------------------------------------------------------------
FROM python:3.11.8-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Install build dependencies for C extensions and SQLite bindings
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create isolated virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
COPY docker/constraints.txt ./constraints.txt
COPY wheels* ./wheels/

# Install lightweight CPU-only PyTorch first (satisfies sentence-transformers requirement,
# eliminating >2.5 GB of CUDA and NVIDIA runtime packages for a 186 MB CPU wheel)
RUN pip install --no-cache-dir --default-timeout=120 --retries=5 \
    torch==2.2.2+cpu \
    --extra-index-url https://download.pytorch.org/whl/cpu

# Install dependencies: offline from vendored wheels if present, otherwise with constraints
RUN if [ -d "wheels" ] && [ -n "$(ls -A wheels 2>/dev/null)" ]; then \
        echo "Installing offline from vendored wheels..." && \
        pip install --no-cache-dir --no-index --find-links=wheels -c constraints.txt -r requirements.txt; \
    else \
        echo "Installing pinned dependencies with constraints..." && \
        pip install --no-cache-dir --default-timeout=120 --retries=5 -c constraints.txt -r requirements.txt; \
    fi


# ------------------------------------------------------------------------------
# Stage 2: Runtime Base (Slim, Non-Root User, Security Hardened)
# ------------------------------------------------------------------------------
FROM python:3.11.8-slim AS runtime-base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_DATASETS_OFFLINE=1 \
    ANONYMIZED_TELEMETRY=False

# Minimal runtime packages: curl for healthchecks, sqlite3 CLI for database inspect
RUN apt-get update && apt-get install -y --no-install-recommends \
    sqlite3 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy virtualenv from builder
COPY --from=builder /opt/venv /opt/venv

# Create dedicated non-root application user (UID 1000)
RUN useradd -m -u 1000 -s /bin/bash appuser

WORKDIR /app

# Prepare application data, model, and configuration directories
RUN mkdir -p /app/data/database /app/data/documents /app/vectorstore /app/models /app/.streamlit \
    && chown -R appuser:appuser /app

# Copy application source code with non-root ownership
COPY --chown=appuser:appuser . /app

# Switch to non-root user before seeding database so runtime files have correct ownership
USER appuser

# Initialize database to pre-seed schema & views
RUN python -m app.database.init_db


# ------------------------------------------------------------------------------
# Stage 3: Backend Service Target (FastAPI)
# ------------------------------------------------------------------------------
FROM runtime-base AS backend

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
    CMD curl -f http://127.0.0.1:8000/api/v1/ready || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]


# ------------------------------------------------------------------------------
# Stage 4: UI Service Target (Streamlit)
# ------------------------------------------------------------------------------
FROM runtime-base AS ui

USER appuser

EXPOSE 8501

HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
    CMD curl -f http://127.0.0.1:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "ui/app.py", "--server.port=8501", "--server.address=0.0.0.0"]
