import json
from pathlib import Path
import sys
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.run_eval import compute_retrieval_metrics_at_k

with open("evaluation/dataset/dev_split.json", "r", encoding="utf-8") as f:
    dev_cases = json.load(f)

doc_cases = [c for c in dev_cases if c.get("expected_query_type") in ("DOCUMENT_QUERY", "HYBRID_QUERY") and c.get("expected_source_record_ids")]

precisions = {3: [], 5: [], 8: [], 10: []}
recalls = {3: [], 5: [], 8: [], 10: []}

for tc in doc_cases:
    q = tc["question"]
    exp = tc.get("expected_source_record_ids", [])
    m = compute_retrieval_metrics_at_k(q, exp, (3, 5, 8, 10))
    for k in (3, 5, 8, 10):
        if f"p@{k}" in m:
            precisions[k].append(m[f"p@{k}"])
            recalls[k].append(m[f"r@{k}"])

print(f"Evaluated {len(doc_cases)} doc/hybrid cases in dev split:")
for k in (3, 5, 8, 10):
    print(f"  P@{k}: {np.mean(precisions[k]):.4f} | R@{k}: {np.mean(recalls[k]):.4f}")

