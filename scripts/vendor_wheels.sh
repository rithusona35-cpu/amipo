#!/usr/bin/env bash
# ==============================================================================
# PS7: Vendor Pinned Wheels for 100% Offline Reproducible Builds
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "=========================================================="
echo "  VENDORED WHEELS GENERATOR FOR REPRODUCIBLE BUILDS"
echo "=========================================================="
mkdir -p "${PROJECT_ROOT}/wheels"

echo "Downloading pinned wheels into ${PROJECT_ROOT}/wheels/..."
pip download \
    --dest "${PROJECT_ROOT}/wheels" \
    --prefer-binary \
    -r "${PROJECT_ROOT}/requirements.txt"

WHEEL_COUNT=$(ls -1 "${PROJECT_ROOT}/wheels"/*.whl 2>/dev/null | wc -l || echo "0")
echo "Successfully downloaded ${WHEEL_COUNT} pinned wheels to wheels/"
echo "Offline build can now run with: docker build -t local-qa ."
