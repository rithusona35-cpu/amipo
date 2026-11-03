import json
from pathlib import Path
import re
import sys
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import default_retriever, get_cached_bm25_index
from app.retrieval.hybrid import hybrid_search
from app.retrieval.vector_search import vector_search

with open("evaluation/dataset/dev_split.json", "r", encoding="utf-8") as f:
    dev_cases = json.load(f)

# Evaluate with current retriever vs pure relevance retriever
def eval_cases(retriever_fn, label):
    precisions = {3: [], 5: []}
    recalls = {3: [], 5: []}
    ranks = []

    doc_cases = [c for c in dev_cases if any("_p" in s and "_c" in s for s in c.get("expected_source_record_ids", []))]

    for tc in doc_cases:
        q = tc["question"]
        expected = [s.lower() for s in tc.get("expected_source_record_ids", []) if "_p" in s and "_c" in s]
        retrieved = retriever_fn(q, 10)
        retrieved_ids = [r.chunk_id.lower() for r in retrieved]

        first_rank = None
        for r_idx, rid in enumerate(retrieved_ids, 1):
            if any(exp in rid or rid in exp for exp in expected):
                first_rank = r_idx
                break
        if first_rank:
            ranks.append(first_rank)

        for k in (3, 5):
            sub = retrieved_ids[:k]
            matched = sum(1 for exp in expected if any(exp in r or r in exp for r in sub))
            precisions[k].append(matched / k)
            recalls[k].append(matched / len(expected) if expected else 1.0)

    print(f"=== {label} ({len(doc_cases)} doc cases) ===")
    print(f"P@3: {np.mean(precisions[3]):.4f} | P@5: {np.mean(precisions[5]):.4f}")
    print(f"R@3: {np.mean(recalls[3]):.4f} | R@5: {np.mean(recalls[5]):.4f}")
    if ranks:
        print(f"Mean Rank: {np.mean(ranks):.2f} | Median Rank: {np.median(ranks):.1f}")
    print()

eval_cases(default_retriever, "CURRENT DEFAULT RETRIEVER")

