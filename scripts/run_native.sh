#!/usr/bin/env bash
# ==============================================================================
# PS7: Native (Non-Docker) Host Execution Script (Bash)
# ==============================================================================
# Step C9 Alternative Path: Runs the entire offline stack directly on the host
# with minimal memory overhead and zero container virtualization.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "=========================================================="
echo "  NATIVE HOST STACK RUNNER (OFFLINE, ZERO-DOCKER)"
echo "=========================================================="

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_DATASETS_OFFLINE=1
export ANONYMIZED_TELEMETRY=False
export STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

# 1. Check Ollama reachability on localhost:11434
echo "[1/3] Checking local Ollama daemon..."
if curl -s http://127.0.0.1:11434/api/tags > /dev/null; then
    echo "      Ollama daemon is active on http://127.0.0.1:11434"
else
    echo "      WARNING: Ollama daemon is not responding!"
    echo "      Start Ollama with: OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_KEEP_ALIVE=5m ollama serve"
fi

# 2. Ensure database is initialized
echo "[2/3] Checking database initialization..."
if [ ! -f "data/database/institution.db" ]; then
    echo "      Initializing SQLite database..."
    python3 -m app.database.init_db
fi
echo "      Database is ready."

# 3. Start services
echo "[3/3] Launching FastAPI backend and Streamlit UI..."
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!
trap "kill -9 ${BACKEND_PID} 2>/dev/null || true" EXIT

sleep 2
streamlit run ui/app.py --server.port 8501 --server.address 127.0.0.1
