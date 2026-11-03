"""Retrieval Diagnostic Script for STEP RANKING.

Inspects document and hybrid test cases, prints per query:
- First relevant chunk rank (or "missing")
- Retrieved chunks with vector score, keyword score, authority rank, recency, fused score, and final rank
- Distribution summary (mean, median, rank 1..5, >5, missing)
"""

import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import default_retriever, get_cached_bm25_index
from app.retrieval.hybrid import hybrid_search
from app.retrieval.vector_search import vector_search

def load_cases(path: Path) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def run_diagnostic(cases_file: Path, label: str):
    cases = load_cases(cases_file)
    # Filter for document and hybrid cases
    target_cases = []
    for c in cases:
        cat = c.get("category", "")
        exp_ids = c.get("expected_source_record_ids", [])
        has_doc_sources = any("_p" in s and "_c" in s for s in exp_ids)
        if cat in ("simple_document", "multi_source") or has_doc_sources:
            target_cases.append(c)

    print("=" * 90)
    print(f"RETRIEVAL DIAGNOSTIC: {label} ({len(target_cases)} cases)")
    print("=" * 90)

    ranks: List[Optional[int]] = []
    first_hit_distribution: Dict[str, int] = {
        "Rank 1": 0,
        "Rank 2": 0,
        "Rank 3": 0,
        "Rank 4": 0,
        "Rank 5": 0,
        "> Rank 5": 0,
        "Missing": 0,
    }

    bm25 = get_cached_bm25_index()

    for idx, tc in enumerate(target_cases, 1):
        cid = tc.get("id", f"case_{idx}")
        cat = tc.get("category", "")
        q = tc["question"]
        expected = [s.lower() for s in tc.get("expected_source_record_ids", []) if ("_p" in s and "_c" in s)]
        if not expected:
            # Fall back to all expected if none have _p and _c
            expected = [s.lower() for s in tc.get("expected_source_record_ids", [])]

        # Call default_retriever with top_k=10 to observe full ranking
        retrieved = default_retriever(q, top_k=10)

        # Find rank of first relevant chunk
        first_rank: Optional[int] = None
        matching_chunk_id: Optional[str] = None

        for r_idx, chunk in enumerate(retrieved, start=1):
            c_id_lower = chunk.chunk_id.lower()
            if any(exp in c_id_lower or c_id_lower in exp for exp in expected):
                first_rank = r_idx
                matching_chunk_id = chunk.chunk_id
                break

        if first_rank is not None:
            ranks.append(first_rank)
            if first_rank == 1:
                first_hit_distribution["Rank 1"] += 1
            elif first_rank == 2:
                first_hit_distribution["Rank 2"] += 1
            elif first_rank == 3:
                first_hit_distribution["Rank 3"] += 1
            elif first_rank == 4:
                first_hit_distribution["Rank 4"] += 1
            elif first_rank == 5:
                first_hit_distribution["Rank 5"] += 1
            else:
                first_hit_distribution["> Rank 5"] += 1
        else:
            ranks.append(None)
            first_hit_distribution["Missing"] += 1

        print(f"\n--- [{idx}/{len(target_cases)}] Case {cid} ({cat}) ---")
        print(f"Query: \"{q}\"")
        print(f"Expected IDs: {expected}")
        print(f"First Relevant Rank: {first_rank if first_rank is not None else 'MISSING'} (Matched: {matching_chunk_id})")
        print(f"{'Rank':<5} | {'Chunk ID':<30} | {'VecScore':<9} | {'BM25Score':<9} | {'Fused':<7} | {'Auth':<5} | {'Recency':<12} | {'IsExpected'}")
        print("-" * 90)

        for r_idx, chunk in enumerate(retrieved, start=1):
            meta = chunk.metadata or {}
            vec_s = meta.get("dense_score", 0.0)
            bm25_s = meta.get("sparse_score", 0.0)
            fused_s = chunk.score
            auth = getattr(chunk, "authority_rank", 1)
            rec = getattr(chunk, "effective_date", "") or "N/A"
            c_id_lower = chunk.chunk_id.lower()
            is_exp = "YES ***" if any(exp in c_id_lower or c_id_lower in exp for exp in expected) else "no"
            print(f"{r_idx:<5} | {chunk.chunk_id:<30} | {vec_s:<9.4f} | {bm25_s:<9.4f} | {fused_s:<7.4f} | {auth:<5} | {rec:<12} | {is_exp}")

    valid_ranks = [r for r in ranks if r is not None]
    print("\n" + "=" * 90)
    print(f"SUMMARY OF RANK DISTRIBUTION ({label})")
    print("=" * 90)
    print(f"Total Cases Evaluated   : {len(target_cases)}")
    print(f"Relevant Found (Any K) : {len(valid_ranks)} ({len(valid_ranks)/len(target_cases)*100:.1f}%)")
    print(f"Missing                : {len(target_cases) - len(valid_ranks)}")
    if valid_ranks:
        print(f"Mean First Rank        : {np.mean(valid_ranks):.2f}")
        print(f"Median First Rank      : {np.median(valid_ranks):.1f}")
    for k, v in first_hit_distribution.items():
        pct = (v / len(target_cases)) * 100
        print(f"  {k:<12}: {v:2d} ({pct:5.1f}%)")
    print("=" * 90)

if __name__ == "__main__":
    test_cases_path = PROJECT_ROOT / "evaluation" / "test_cases.json"
    dev_split_path = PROJECT_ROOT / "evaluation" / "dataset" / "dev_split.json"
    
    # Run diagnostic on dev split
    run_diagnostic(dev_split_path, "DEV SPLIT")
    # Run diagnostic on full test cases
    run_diagnostic(test_cases_path, "FULL TEST CASES")

