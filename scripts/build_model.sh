#!/usr/bin/env bash
set -euo pipefail

echo "============================================================"
echo " Building specialized model: institution-qa"
echo "============================================================"

MODELFILE="models/Modelfile"

if [ ! -f "$MODELFILE" ]; then
    echo "Error: $MODELFILE not found." >&2
    exit 1
fi

echo ">>> Running: ollama create institution-qa -f $MODELFILE"
ollama create institution-qa -f "$MODELFILE"

echo ">>> Model 'institution-qa' built successfully!"

echo ">>> Running Smoke Test 1: Out-of-Scope / Zero Evidence Refusal..."
RESPONSE_1=$(curl -s -X POST http://localhost:11434/api/generate \
  -H "Content-Type: application/json" \
  -d '{
    "model": "institution-qa",
    "prompt": "=== QUESTION ===\nWhat is the secret recipe of the cafeteria cookies?\n\n=== EVIDENCE BUNDLE ===\n[No relevant institutional evidence found.]\n\n=== RESPONSE INSTRUCTIONS ===\nSynthesize the answer grounded strictly in the evidence above.\nEvery factual claim must cite its exact Evidence ID in brackets like [record_id].\nIf the evidence is missing or insufficient to answer, you must respond ONLY with: \"I could not find sufficient information in the available institutional data.\"",
    "stream": false,
    "options": {"temperature": 0}
  }' | grep -o '"response":"[^"]*"' || true)

echo "Response 1: $RESPONSE_1"
if echo "$RESPONSE_1" | grep -q "I could not find sufficient information in the available institutional data."; then
    echo " Smoke Test 1 Passed (Exact refusal verified)"
else
    echo " Smoke Test 1 Warning: Refusal message mismatch"
fi

echo ">>> Running Smoke Test 2: In-Scope Document Evidence Citation..."
RESPONSE_2=$(curl -s -X POST http://localhost:11434/api/generate \
  -H "Content-Type: application/json" \
  -d '{
    "model": "institution-qa",
    "prompt": "=== QUESTION ===\nWhat is the minimum attendance required?\n\n=== EVIDENCE BUNDLE ===\n--- RETRIEVED DOCUMENT EVIDENCE ---\nEvidence ID: [attendance_policy_p1_c1]\nSource: attendance_policy.pdf | Section: Minimum Attendance | Page: 1\nContent: Students must maintain a minimum attendance of 75% in each enrolled course to be eligible for end-semester examinations.\n\n=== RESPONSE INSTRUCTIONS ===\nSynthesize the answer grounded strictly in the evidence above.\nEvery factual claim must cite its exact Evidence ID in brackets like [record_id].\nIf the evidence is missing or insufficient to answer, you must respond ONLY with: \"I could not find sufficient information in the available institutional data.\"",
    "stream": false,
    "options": {"temperature": 0}
  }' | grep -o '"response":"[^"]*"' || true)

echo "Response 2: $RESPONSE_2"
if echo "$RESPONSE_2" | grep -q "\[attendance_policy_p1_c1\]"; then
    echo " Smoke Test 2 Passed (Valid inline citation verified)"
else
    echo " Smoke Test 2 Warning: Citation mismatch"
fi

echo "============================================================"
echo " Build & Verification Complete for institution-qa"
echo "============================================================"
