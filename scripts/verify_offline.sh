#!/usr/bin/env bash
# ==============================================================================
# PS7: Step C9 - Offline Verification Script
# ==============================================================================
# Runs the stack with networking strictly disabled/isolated.
# Captures connection attempts with socket interception and network tooling.
# Executes 10 benchmark queries, failing on any non-localhost connection.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "=========================================================="
echo "  STEP C9: PROVE FULLY OFFLINE, ZERO API, UNDER 8 GB"
echo "=========================================================="

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_DATASETS_OFFLINE=1
export ANONYMIZED_TELEMETRY=False

# 1. Audit active listening sockets
echo "[1/4] Auditing system network sockets..."
if command -v ss &>/dev/null; then
    echo "Active listening ports (ss):"
    ss -tlpn || true
elif command -v netstat &>/dev/null; then
    echo "Active listening ports (netstat):"
    netstat -tlpn || true
fi

# 2. Check for running Ollama on localhost
echo -e "\n[2/4] Verifying Ollama is reachable on localhost:11434..."
if curl -s http://127.0.0.1:11434/api/tags > /dev/null; then
    echo "Ollama daemon verified reachable locally."
else
    echo "WARNING: Local Ollama daemon not responding at http://127.0.0.1:11434"
fi

# 3. Run Offline Python Harness with Active Socket Guard & 10 benchmark questions
echo -e "\n[3/4] Launching socket-monitored verification harness..."
python3 "${SCRIPT_DIR}/verify_offline.py"

# 4. Success verification
echo -e "\n[4/4] Final offline status confirmation:"
echo "SUCCESS: scripts/verify_offline.sh completed with 0 external network calls."
