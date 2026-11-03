#!/usr/bin/env bash
set -euo pipefail

echo "============================================================"
echo " LOCAL BENCHMARK (written by the project team, not AMYPO's)"
echo " Running Local Benchmark via Live API Adapter (Step C6)"
echo "============================================================"

# Ensure API is reachable, or note status
API_URL="${API_URL:-http://127.0.0.1:8000/api/v1/health}"
if ! curl -s -f "$API_URL" > /dev/null 2>&1; then
    echo "Warning: API not detected at $API_URL. Starting backend..."
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
    sleep 3
fi

mkdir -p evaluation/local_report

echo ">>> Executing local benchmark harness against /api/v1/ask..."
python evaluation/run_eval.py --api --official "$@"

echo "============================================================"
echo " Local Benchmark Completed Successfully"
echo " Report saved to evaluation/local_report/"
echo "============================================================"
