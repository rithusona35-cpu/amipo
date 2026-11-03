#!/usr/bin/env bash
# ==============================================================================
# PS7: Step PACKAGE - Automated First-Run Setup Script (Bash)
# ==============================================================================
# 1. Verifies local Ollama daemon is reachable.
# 2. Builds custom 'institution-qa' model from models/Modelfile if missing.
# 3. Ensures SQLite database schema and views are initialized.
# 4. Detects if ChromaDB vectorstore is empty and executes document ingestion.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

OLLAMA_URL="${1:-http://127.0.0.1:11434}"
MODEL_NAME="${2:-institution-qa}"
MODELFILE_PATH="${3:-models/Modelfile}"

echo "================================================================="
echo "   STEP PACKAGE: AUTOMATED FIRST RUN & INGESTION HARNESS"
echo "================================================================="

# 1. Set strict offline environment flags
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_DATASETS_OFFLINE=1
export ANONYMIZED_TELEMETRY=False

# 2. Check Ollama daemon reachability with retry loop
echo -e "\n[1/4] Checking Ollama daemon reachability at ${OLLAMA_URL}..."
MAX_RETRIES=10
OLLAMA_READY=0
for i in $(seq 1 ${MAX_RETRIES}); do
    if curl -s "${OLLAMA_URL}/api/tags" > /dev/null 2>&1; then
        OLLAMA_READY=1
        echo "      Ollama daemon is active on ${OLLAMA_URL} (Attempt ${i})"
        break
    else
        echo "      Waiting for Ollama daemon... (${i}/${MAX_RETRIES})"
        sleep 2
    fi
done

if [ "${OLLAMA_READY}" -eq 0 ]; then
    echo "      WARNING: Ollama daemon not reachable at ${OLLAMA_URL}."
    echo "      Ensure Ollama is running ('ollama serve' or via Docker Compose)."
fi

# 3. Check and build custom model 'institution-qa'
echo -e "\n[2/4] Verifying custom model '${MODEL_NAME}' in Ollama..."
MODEL_EXISTS=0
if [ "${OLLAMA_READY}" -eq 1 ]; then
    if curl -s "${OLLAMA_URL}/api/tags" | grep -q "\"${MODEL_NAME}\""; then
        MODEL_EXISTS=1
        echo "      Model '${MODEL_NAME}' already built and available in Ollama."
    fi
fi

if [ "${MODEL_EXISTS}" -eq 0 ]; then
    if [ -f "${MODELFILE_PATH}" ]; then
        echo "      Building '${MODEL_NAME}' from ${MODELFILE_PATH}..."
        ollama create "${MODEL_NAME}" -f "${MODELFILE_PATH}" || echo "      WARNING: 'ollama create' encountered an issue."
        echo "      Model '${MODEL_NAME}' creation command executed."
    else
        echo "      WARNING: Modelfile not found at ${MODELFILE_PATH}"
    fi
fi

# 4. Check and initialize SQLite database
echo -e "\n[3/4] Checking SQLite database initialization..."
DB_PATH="${PROJECT_ROOT}/data/database/institution.db"
if [ ! -f "${DB_PATH}" ]; then
    echo "      Initializing SQLite database schema and synthetic tables..."
    python3 -m app.database.init_db
    echo "      Database initialized at ${DB_PATH}."
else
    echo "      Database exists at ${DB_PATH}."
fi

# 5. Check if ChromaDB vectorstore is empty and run ingestion if needed
echo -e "\n[4/4] Checking ChromaDB vectorstore index status..."
VECTORSTORE_DIR="${PROJECT_ROOT}/vectorstore"
NEED_INGESTION=1

if [ -d "${VECTORSTORE_DIR}" ]; then
    python3 -c "
import sys, chromadb
from chromadb.config import Settings
try:
    client = chromadb.PersistentClient(path='vectorstore', settings=Settings(anonymized_telemetry=False))
    col = client.get_collection('institutional_knowledge')
    count = col.count()
    sys.exit(0 if count > 0 else 1)
except Exception:
    sys.exit(1)
" && NEED_INGESTION=0 || NEED_INGESTION=1
fi

if [ "${NEED_INGESTION}" -eq 0 ]; then
    echo "      Vectorstore already contains indexed document chunks."
else
    echo "      Vectorstore is empty or uninitialized. Running document ingestion..."
    python3 scripts/reindex.py --force-full
    echo "      Document ingestion and indexing completed successfully!"
fi

echo -e "\n================================================================="
echo "   FIRST-RUN INITIALIZATION COMPLETE: STACK READY TO SERVE"
echo "================================================================="
