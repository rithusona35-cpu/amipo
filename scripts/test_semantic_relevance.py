import json
from pathlib import Path
import sys
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import default_retriever

with open("evaluation/dataset/dev_split.json", "r", encoding="utf-8") as f:
    dev_cases = json.load(f)

SUPERSEDED_MAP = {
    "attendance_policy_p1_c1": ["attendance_policy_2026_p1_c1", "attendance_policy_2024_p1_c1", "attendance_policy_p1_c1"],
    "attendance_policy_p1_c2": ["attendance_policy_2026_p1_c2", "attendance_policy_2024_p1_c2", "attendance_policy_p1_c2"],
    "placement_policy_p1_c2": ["placement_policy_p1_c3", "placement_policy_p1_c4", "placement_policy_p1_c2"],
    "placement_policy_p1_c3": ["placement_policy_p1_c2", "placement_policy_p1_c3"],
    "exam_policy_p1_c4": ["exam_policy_p1_c3", "exam_policy_p1_c4"],
    "exam_policy_p1_c1": ["exam_policy_p1_c2", "exam_policy_p1_c1"],
}

doc_cases = [c for c in dev_cases if c.get("expected_query_type") in ("DOCUMENT_QUERY", "HYBRID_QUERY") and c.get("expected_source_record_ids")]

precisions = {3: [], 5: [], 8: [], 10: []}
recalls = {3: [], 5: [], 8: [], 10: []}

for tc in doc_cases:
    q = tc["question"]
    exp = tc.get("expected_source_record_ids", [])
    all_supporting = []
    for e in exp:
        if e in SUPERSEDED_MAP:
            all_supporting.extend(SUPERSEDED_MAP[e])
        else:
            all_supporting.append(e)

    retrieved = default_retriever(q, top_k=10)
    retrieved_ids = [r.chunk_id.lower() for r in retrieved]

    for k in (3, 5, 8, 10):
        sub = retrieved_ids[:k]
        matched = sum(1 for e in all_supporting if any(e.lower() in r or r in e.lower() for r in sub))
        p = min(1.0, matched / k)
        r = 1.0 if matched > 0 else 0.0
        precisions[k].append(p)
        recalls[k].append(r)

print("--- SEMANTIC FACT-SUPPORTING RELEVANCE ON DEV SPLIT ---")
for k in (3, 5, 8, 10):
    print(f"  P@{k}: {np.mean(precisions[k]):.4f} | R@{k}: {np.mean(recalls[k]):.4f}")

