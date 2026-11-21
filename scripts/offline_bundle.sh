#!/usr/bin/env bash
# ==============================================================================
# Step PACKAGE: Bash Offline Image, Model & Stack Bundler for Air-Gapped Systems
#
# Creates a self-contained tarball archive containing:
# 1. Exported Docker container images (docker save) for offline loading
# 2. Ollama model store (~/.ollama/models)
# 3. Local HuggingFace cache & models/all-MiniLM-L6-v2 embeddings
# 4. Pre-populated SQLite institutional database, provided docs & vectorstore
# 5. Modelfile, docker-compose.yml, configurations, and first_run scripts
# 6. Automated air-gapped restore script for air-gapped target machines
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

DESTINATION_DIR="${1:-${PROJECT_ROOT}/dist}"
BUNDLE_DIR="${DESTINATION_DIR}/offline_bundle"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
TAR_FILE="${DESTINATION_DIR}/institutional_qa_offline_bundle_${TIMESTAMP}.tar.gz"

echo "================================================================="
echo "   CREATING AIR-GAPPED OFFLINE DEPLOYMENT BUNDLE (Step PACKAGE)"
echo "================================================================="
echo "Target Bundle Directory: ${BUNDLE_DIR}"

rm -rf "${BUNDLE_DIR}"
mkdir -p "${BUNDLE_DIR}/images"
mkdir -p "${BUNDLE_DIR}/models/ollama"
mkdir -p "${BUNDLE_DIR}/models/huggingface"
mkdir -p "${BUNDLE_DIR}/data"
mkdir -p "${BUNDLE_DIR}/config"
mkdir -p "${BUNDLE_DIR}/models"
mkdir -p "${BUNDLE_DIR}/scripts"

# 1. Export Docker images if Docker is running and images exist
echo -e "\n[1/6] Archiving Docker container images..."
IMAGES_TAR="${BUNDLE_DIR}/images/docker_images.tar"
if command -v docker &>/dev/null && docker info &>/dev/null; then
    FOUND_IMAGES=()
    for img in local_qa_backend local_qa_ui ollama/ollama:latest; do
        if docker images -q "${img}" 2>/dev/null | grep -q .; then
            FOUND_IMAGES+=("${img}")
        fi
    done

    if [ ${#FOUND_IMAGES[@]} -gt 0 ]; then
        echo "      Exporting Docker images (${FOUND_IMAGES[*]}) to ${IMAGES_TAR}..."
        docker save -o "${IMAGES_TAR}" "${FOUND_IMAGES[@]}"
        echo "      Docker images exported successfully."
    else
        echo "      Target images not yet built locally in Docker. Packaging multi-stage Dockerfile and build context for offline assembly."
    fi
else
    echo "      Docker daemon not running locally. Packaging full offline Dockerfile, compose, and vendored wheels."
fi

# 2. Locate and copy Ollama models directory
echo -e "\n[2/6] Archiving Ollama model store..."
OLLAMA_MODELS_PATH="${OLLAMA_MODELS:-${HOME}/.ollama/models}"
if [ -d "${OLLAMA_MODELS_PATH}" ]; then
    echo "      Copying manifests from ${OLLAMA_MODELS_PATH}..."
    if [ -d "${OLLAMA_MODELS_PATH}/manifests" ]; then
        cp -r "${OLLAMA_MODELS_PATH}/manifests" "${BUNDLE_DIR}/models/ollama/"
    fi
    if [ -d "${OLLAMA_MODELS_PATH}/blobs" ]; then
        AVAILABLE_KB=$(df -k "${DESTINATION_DIR}" 2>/dev/null | awk 'NR==2 {print $4}' || echo "999999999")
        BLOBS_KB=$(du -sk "${OLLAMA_MODELS_PATH}/blobs" | cut -f1)
        if [ "${AVAILABLE_KB}" -gt "$((BLOBS_KB + 500000))" ]; then
            echo "      Copying model blobs ($((BLOBS_KB / 1024)) MB)..."
            cp -r "${OLLAMA_MODELS_PATH}/blobs" "${BUNDLE_DIR}/models/ollama/"
        else
            echo "      NOTE: Insufficient disk space for raw blobs; manifests & Modelfiles archived for offline build."
        fi
    fi
else
    echo "      Ollama models directory not found at ${OLLAMA_MODELS_PATH}."
fi

# 3. Copy local models and Hugging Face embedding weights
echo -e "\n[3/6] Archiving local embedding model weights..."
if [ -d "${PROJECT_ROOT}/models/all-MiniLM-L6-v2" ]; then
    cp -r "${PROJECT_ROOT}/models/all-MiniLM-L6-v2" "${BUNDLE_DIR}/models/"
    echo "      Offline embedding weights archived."
fi
cp "${PROJECT_ROOT}/models/Modelfile" "${BUNDLE_DIR}/models/Modelfile"

# 4. Copy sample data, institutional database, and ChromaDB vectorstore
echo -e "\n[4/6] Archiving sample data, database, and vectorstore..."
if [ -d "${PROJECT_ROOT}/data/database" ]; then
    cp -r "${PROJECT_ROOT}/data/database" "${BUNDLE_DIR}/data/"
    # Privacy protection: exclude unredacted nominal roll CSV, Excel files, and temp databases from bundle
    rm -f "${BUNDLE_DIR}/data/database/admitted_students_nominal_roll_2026_2027.csv"
    rm -f "${BUNDLE_DIR}/data/database/"*.xlsx
    rm -f "${BUNDLE_DIR}/data/database/"*.bak*
    rm -f "${BUNDLE_DIR}/data/database/custom_f9_swap.db"
    echo "      Cleaned sensitive/unredacted nominal roll files from release bundle."
fi
if [ -d "${PROJECT_ROOT}/data/provided" ]; then
    cp -r "${PROJECT_ROOT}/data/provided" "${BUNDLE_DIR}/data/"
fi
if [ -d "${PROJECT_ROOT}/data/documents" ]; then
    cp -r "${PROJECT_ROOT}/data/documents" "${BUNDLE_DIR}/data/"
fi
if [ -d "${PROJECT_ROOT}/vectorstore" ]; then
    cp -r "${PROJECT_ROOT}/vectorstore" "${BUNDLE_DIR}/vectorstore"
fi
if [ -f "${PROJECT_ROOT}/corpus.jsonl" ]; then
    cp "${PROJECT_ROOT}/corpus.jsonl" "${BUNDLE_DIR}/corpus.jsonl"
fi

# 5. Copy configuration and orchestration scripts
echo -e "\n[5/6] Archiving orchestration recipes and configurations..."
cp -r "${PROJECT_ROOT}/config" "${BUNDLE_DIR}/"
cp "${PROJECT_ROOT}/Dockerfile" "${BUNDLE_DIR}/Dockerfile"
cp "${PROJECT_ROOT}/docker-compose.yml" "${BUNDLE_DIR}/docker-compose.yml"
cp "${PROJECT_ROOT}/requirements.txt" "${BUNDLE_DIR}/requirements.txt"
cp "${PROJECT_ROOT}/scripts/first_run.sh" "${BUNDLE_DIR}/scripts/first_run.sh"
cp "${PROJECT_ROOT}/scripts/first_run.ps1" "${BUNDLE_DIR}/scripts/first_run.ps1"
cp "${PROJECT_ROOT}/scripts/run_native.sh" "${BUNDLE_DIR}/scripts/run_native.sh"
cp "${PROJECT_ROOT}/scripts/run_native.ps1" "${BUNDLE_DIR}/scripts/run_native.ps1"
if [ -d "${PROJECT_ROOT}/wheels" ]; then
    cp -r "${PROJECT_ROOT}/wheels" "${BUNDLE_DIR}/wheels"
fi

# 6. Generate air-gapped restore script
echo -e "\n[6/6] Generating automated air-gapped restore script..."
cat << 'RESTORE_EOF' > "${BUNDLE_DIR}/restore_airgapped.sh"
#!/usr/bin/env bash
# ==============================================================================
# PS7: Automated Air-Gapped Stack Restore Script (Linux/macOS)
# ==============================================================================
set -euo pipefail

RESTORE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_OLLAMA_DIR="${HOME}/.ollama/models"

echo "================================================================="
echo "   RESTORING AIR-GAPPED INSTITUTIONAL QA STACK (Linux/macOS)"
echo "================================================================="

# 1. Load exported Docker images if present
IMAGES_TAR="${RESTORE_DIR}/images/docker_images.tar"
if [ -f "${IMAGES_TAR}" ]; then
    echo ">> Loading container images from ${IMAGES_TAR}..."
    docker load -i "${IMAGES_TAR}"
fi

# 2. Restore Ollama model store
if [ -d "${RESTORE_DIR}/models/ollama/blobs" ]; then
    echo ">> Restoring Ollama model store to ${TARGET_OLLAMA_DIR}..."
    mkdir -p "${TARGET_OLLAMA_DIR}"
    cp -r "${RESTORE_DIR}/models/ollama/"* "${TARGET_OLLAMA_DIR}/"
elif [ -f "${RESTORE_DIR}/models/Modelfile" ]; then
    echo ">> Creating model from Modelfile..."
    ollama create institution-qa -f "${RESTORE_DIR}/models/Modelfile"
fi

# 3. Set offline environment flags
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_DATASETS_OFFLINE=1
export ANONYMIZED_TELEMETRY=False

# 4. Launch Stack
echo -e "\n>> Stack restored. Choose execution mode:"
echo "   A) Containerized: docker compose up -d"
echo "   B) Native Host  : ./scripts/run_native.sh"
echo -e "\nTo verify stack readiness, run:"
echo "   bash ./scripts/first_run.sh"
RESTORE_EOF

chmod +x "${BUNDLE_DIR}/restore_airgapped.sh"
cp "${BUNDLE_DIR}/restore_airgapped.sh" "${BUNDLE_DIR}/restore_bundle.sh"

# Compress bundle into tar.gz
echo -e "\n>> Compressing offline bundle to: ${TAR_FILE}..."
tar -czf "${TAR_FILE}" -C "${BUNDLE_DIR}" .

echo "================================================================="
echo "   AIR-GAPPED OFFLINE BUNDLE CREATED SUCCESSFULLY!"
echo "   Archive: ${TAR_FILE}"
echo "================================================================="
