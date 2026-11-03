import json
from pathlib import Path
import re
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.experiment_ranking import experiment_retriever, doc_cases

for tc in doc_cases:
    q = tc["question"]
    cid = tc.get("id", "")
    expected = [s.lower() for s in tc.get("expected_source_record_ids", []) if "_p" in s and "_c" in s]
    retrieved = experiment_retriever(q, top_k=10, near_equal_margin=0.03, do_window_expansion=False)
    retrieved_ids = [r.chunk_id.lower() for r in retrieved]

    first_rank = None
    for r_idx, rid in enumerate(retrieved_ids, 1):
        if any(exp in rid or rid in exp for exp in expected):
            first_rank = r_idx
            break

    if first_rank is None or first_rank > 3:
        print(f"Case {cid}: '{q}'")
        print(f"  Expected: {expected}")
        print(f"  First Rank: {first_rank}")
        print("  Retrieved Top 5:")
        for r_idx, r in enumerate(retrieved[:5], 1):
            print(f"    {r_idx}. {r.chunk_id} (score={r.score:.4f}, date={getattr(r, 'effective_date', '')})")
        print()

