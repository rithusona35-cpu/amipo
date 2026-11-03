import json
from pathlib import Path
import re
import sys
from typing import List, Tuple
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings
from app.core.orchestrator import get_cached_bm25_index
from app.retrieval.bm25_search import BM25Index
from app.retrieval.vector_search import RetrievalResult, vector_search

with open("evaluation/dataset/dev_split.json", "r", encoding="utf-8") as f:
    dev_cases = json.load(f)

doc_cases = [c for c in dev_cases if any("_p" in s and "_c" in s for s in c.get("expected_source_record_ids", []))]
bm25_idx = get_cached_bm25_index()

def experiment_retriever(
    query: str,
    top_k: int = 10,
    w_vec: float = 0.70,
    w_bm25: float = 0.30,
    floor: float = 0.30,
    near_equal_margin: float = 0.03,
    do_window_expansion: bool = False,
) -> List[RetrievalResult]:
    # 1. Normalize query
    try:
        from app.core.normalize import normalize_query_text
        search_query = normalize_query_text(query)
    except Exception:
        search_query = query

    dense_results = vector_search(query=search_query, top_k=max(top_k * 3, 10), similarity_floor=max(0.0, floor - 0.20))
    sparse_results = bm25_idx.search(query=search_query, top_k=max(top_k * 3, 10), min_score=0.0) if bm25_idx else []

    dense_map = {r.chunk_id: r for r in dense_results}
    sparse_map = {r.chunk_id: r for r in sparse_results}
    all_chunk_ids = set(dense_map.keys()).union(set(sparse_map.keys()))

    fused_candidates: List[RetrievalResult] = []
    for cid in all_chunk_ids:
        d = dense_map.get(cid)
        s = sparse_map.get(cid)
        sv = d.score if d else 0.0
        sb = s.score if s else 0.0

        if sv > 0 and sb > 0:
            score = (w_vec * sv) + (w_bm25 * sb)
        else:
            score = max(sv, sb)

        if score < floor:
            continue

        base = d if d else s
        assert base is not None
        fused_candidates.append(
            RetrievalResult(
                chunk_id=base.chunk_id,
                document_id=base.document_id,
                source_file=base.source_file,
                document_type=base.document_type,
                page=base.page,
                section=base.section,
                text=base.text,
                score=round(score, 4),
                metadata={
                    **base.metadata,
                    "dense_score": sv,
                    "sparse_score": sb,
                },
                authority_rank=getattr(base, "authority_rank", 1),
                effective_date=getattr(base, "effective_date", ""),
                version=getattr(base, "version", "1.0"),
                supersedes=getattr(base, "supersedes", None),
            )
        )

    def date_num(d: str) -> int:
        digits = re.sub(r"[^\d]", "", str(d or ""))
        return int(digits) if digits else 0

    # RELEVANCE FIRST SORTING:
    # Chunks are ordered primarily by relevance score (binned into near_equal_margin, or direct score).
    # Within near-equal relevance (e.g. diff <= margin), higher authority (rank 1 < 2)
    # and newer recency break ties.
    def ranking_key(c: RetrievalResult) -> Tuple[float, int, int, float]:
        # Bin score to near_equal_margin so near-equal chunks are grouped
        if near_equal_margin > 0.0:
            score_bin = round(c.score / near_equal_margin) * near_equal_margin
        else:
            score_bin = c.score
        auth = getattr(c, "authority_rank", 1) or 1
        eff_date = getattr(c, "effective_date", "") or ""
        return (
            -score_bin,         # 1. Primary: relevance score (binned)
            auth,               # 2. Tie-breaker 1: authority rank (1=policy, 2=FAQ...)
            -date_num(eff_date),# 3. Tie-breaker 2: recency (newer date first)
            -c.score,           # 4. Tie-breaker 3: exact relevance score
        )

    fused_candidates.sort(key=ranking_key)

    if not do_window_expansion:
        return fused_candidates[:top_k]

    # If window expansion is done, primary hits keep their positions!
    # Expanded neighbours are appended after primary top_k candidates or after their trigger chunk without displacing higher-relevance chunks!
    from app.retrieval.window_expansion import should_expand_chunk, _get_chunk_index_map
    chunk_map = _get_chunk_index_map()
    existing_ids = {c.chunk_id for c in fused_candidates[:top_k]}
    expanded_results = list(fused_candidates[:top_k])

    for c in list(fused_candidates[:top_k]):
        if not should_expand_chunk(c):
            continue
        m = re.search(r"_c(\d+)$", c.chunk_id)
        if not m:
            continue
        c_idx = int(m.group(1))
        for n_idx in [c_idx + 1, c_idx - 1]:
            if n_idx < 0:
                continue
            key = (c.document_id, n_idx)
            neighbour = chunk_map.get(key)
            if neighbour and neighbour.chunk_id not in existing_ids:
                if len(expanded_results) >= top_k + 2:
                    break
                exp_c = RetrievalResult(
                    chunk_id=neighbour.chunk_id,
                    document_id=neighbour.document_id,
                    source_file=neighbour.source_file,
                    document_type=neighbour.document_type,
                    page=neighbour.page,
                    section=neighbour.section,
                    text=neighbour.text,
                    score=round(c.score * 0.90, 4),
                    metadata={**neighbour.to_dict(), "expanded_neighbour": True},
                    authority_rank=getattr(neighbour, "authority_rank", c.authority_rank),
                    effective_date=getattr(neighbour, "effective_date", c.effective_date),
                    version=getattr(neighbour, "version", c.version),
                    supersedes=getattr(neighbour, "supersedes", c.supersedes),
                )
                expanded_results.append(exp_c)
                existing_ids.add(neighbour.chunk_id)

    return expanded_results[:top_k]

for margin in [0.00, 0.02, 0.03, 0.05, 0.08]:
    precisions = {3: [], 5: []}
    recalls = {3: [], 5: []}
    ranks = []
    for tc in doc_cases:
        q = tc["question"]
        expected = [s.lower() for s in tc.get("expected_source_record_ids", []) if "_p" in s and "_c" in s]
        retrieved = experiment_retriever(q, top_k=10, near_equal_margin=margin, do_window_expansion=False)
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

    print(f"Margin {margin:.2f} (No window expansion):")
    print(f"  P@3: {np.mean(precisions[3]):.4f} | P@5: {np.mean(precisions[5]):.4f} | R@3: {np.mean(recalls[3]):.4f} | R@5: {np.mean(recalls[5]):.4f}")
    print(f"  Mean Rank: {np.mean(ranks):.2f} | Median Rank: {np.median(ranks):.1f}")

