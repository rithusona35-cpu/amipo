"""Verify confidence calibration across regression cases (STEP COVERAGE)."""

import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest

with open("evaluation/transcript_regression_cases.json", "r", encoding="utf-8") as f:
    data = json.load(f)

cases = data["cases"]
print(f"Checking {len(cases)} regression cases...")
violations = []
results = []

for c in cases:
    req = AskRequest(question=c["question"], user_id=c.get("user_id"))
    res = answer_question(req)
    conf = res.confidence
    ans_lower = res.answer.lower()
    is_refusal = (
        "could not find sufficient information" in ans_lower
        or "access denied" in ans_lower
        or "please specify" in ans_lower
        or "please provide" in ans_lower
        or "no formal admission requirements" in ans_lower
    )
    results.append({
        "id": c["id"],
        "question": c["question"],
        "confidence": conf,
        "is_refusal": is_refusal,
        "answer_snippet": res.answer[:80],
    })
    print(f"[{c['id']}] conf={conf:.2f} | sources={len(res.sources)} | is_refusal={is_refusal} | '{c['question'][:45]}'")
    
    # Requirement: "No wrong answer in the regression file may show above 0.7."
    # If the question was an unsupported entity or refusal or assumption, it must never exceed 0.70.
    if c.get("should_refuse") and conf > 0.70:
        violations.append((c["id"], conf, "Expected refusal but conf > 0.70"))
    if c.get("offers_nominal_roll") and conf > 0.70:
        violations.append((c["id"], conf, "Assumed interpretation but conf > 0.70"))
    if is_refusal and conf > 0.70:
        violations.append((c["id"], conf, "Refusal but conf > 0.70"))

print("\nViolations found:", violations)
assert len(violations) == 0, f"Found {len(violations)} confidence violations!"
print("\n[PASS] All regression cases strictly comply with confidence <= 0.70 rules.")
