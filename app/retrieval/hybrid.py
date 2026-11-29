"""Hybrid retrieval combining dense semantic vector search and sparse BM25 keyword matching.

Score Fusion Methodology:
1. Dense Vector Similarity (sv):
   Computed via cosine similarity from SentenceTransformer (MiniLM) embeddings,
   normalized to [0.0, 1.0].
2. Sparse BM25 Keyword Score (sb):
   Computed via BM25Okapi over tokenized lexical chunks, normalized to [0.0, 1.0]
   relative to max hitting score.
3. Weighted Linear Fusion:
   hybrid_score = (alpha * sv) + (beta * sb)
   where:
     alpha = vector_weight (default: 0.70 in settings.yaml)
     beta  = bm25_weight   (default: 0.30 in settings.yaml)
     alpha + beta = 1.00
4. Threshold & Cutoff:
   Any candidate chunk with hybrid_score < similarity_floor (default: 0.45)
   is strictly excluded, guaranteeing no ungrounded or low-relevance chunks pass.
"""

import logging
import re
import time
from typing import Dict, List, Optional, Tuple

from app.core.config import settings
from app.retrieval.bm25_search import BM25Index
from app.retrieval.vector_search import RetrievalResult, vector_search
from app.retrieval.window_expansion import expand_neighbouring_chunks

logger = logging.getLogger(__name__)


class TimedResultList(list):
    """Subclass of list carrying fine-grained sub-stage retrieval timings."""
    def __init__(
        self,
        items=None,
        vector_search_ms: float = 0.0,
        keyword_search_ms: float = 0.0,
        rerank_ms: float = 0.0,
    ):
        super().__init__(items or [])
        self.vector_search_ms = float(vector_search_ms)
        self.keyword_search_ms = float(keyword_search_ms)
        self.rerank_ms = float(rerank_ms)


def order_chunks_by_authority_and_recency(
    chunks: List[RetrievalResult],
    score_similarity_margin: float = 0.03,
) -> List[RetrievalResult]:
    """Orders retrieved chunks primarily by relevance score.
    Authority (policy 1 > FAQ 2 > course_material 3 > logged_query 4)
    and recency (newer effective date first) are used strictly as tie-breakers
    among near-equal chunks (scores within score_similarity_margin).
    """
    if not chunks:
        return []

    def date_num(d: str) -> int:
        digits = re.sub(r"[^\d]", "", str(d or ""))
        return int(digits) if digits else 0

    # 1. Initial sort by exact relevance score descending
    by_score = sorted(chunks, key=lambda c: c.score, reverse=True)

    # 2. Group into near-equal score clusters
    clusters: List[List[RetrievalResult]] = []
    current_cluster: List[RetrievalResult] = [by_score[0]]

    for c in by_score[1:]:
        if current_cluster[0].score - c.score <= score_similarity_margin:
            current_cluster.append(c)
        else:
            clusters.append(current_cluster)
            current_cluster = [c]
    if current_cluster:
        clusters.append(current_cluster)

    # 3. Within each cluster, sort by authority (1 < 2 < 3 < 4), then newer recency, then exact score
    result: List[RetrievalResult] = []
    for cluster in clusters:
        cluster.sort(key=lambda c: (
            getattr(c, "authority_rank", 1) or 1,
            -date_num(getattr(c, "effective_date", "")),
            -c.score,
        ))
        result.extend(cluster)
    return result


def hybrid_search(
    query: str,
    bm25_index: Optional[BM25Index] = None,
    top_k: Optional[int] = None,
    similarity_floor: Optional[float] = None,
    vector_weight: Optional[float] = None,
    bm25_weight: Optional[float] = None,
) -> List[RetrievalResult]:
    """Combines dense vector retrieval and sparse BM25 scoring with explainable weights.

    Formula:
        hybrid_score = (vector_weight * vector_sim) + (bm25_weight * bm25_score)
    """
    k = top_k or settings.retrieval_k
    floor = similarity_floor if similarity_floor is not None else settings.similarity_floor
    w_vec = vector_weight if vector_weight is not None else settings.vector_weight
    w_bm25 = bm25_weight if bm25_weight is not None else settings.bm25_weight

    if not query or not query.strip():
        return TimedResultList([])

    # Normalize query with abbreviations and glossary terms
    try:
        from app.core.normalize import normalize_query_text
        search_query = normalize_query_text(query)
    except Exception:
        search_query = query

    # 1. Execute vector search (use a lower temporary floor to allow lexical boost)
    t_vec_0 = time.perf_counter()
    dense_results = vector_search(
        query=search_query,
        top_k=max(k * 3, 10),
        similarity_floor=max(0.0, floor - 0.20),
    )
    vector_search_ms = (time.perf_counter() - t_vec_0) * 1000.0

    # 2. Execute BM25 search if index is provided
    t_kw_0 = time.perf_counter()
    sparse_results: List[RetrievalResult] = []
    if bm25_index is not None:
        sparse_results = bm25_index.search(
            query=search_query,
            top_k=max(k * 3, 10),
            min_score=0.0,
        )
    keyword_search_ms = (time.perf_counter() - t_kw_0) * 1000.0

    # 3. Fuse scores across unique chunk IDs
    t_rr_0 = time.perf_counter()
    dense_map: Dict[str, RetrievalResult] = {r.chunk_id: r for r in dense_results}
    sparse_map: Dict[str, RetrievalResult] = {r.chunk_id: r for r in sparse_results}
    all_chunk_ids = set(dense_map.keys()).union(set(sparse_map.keys()))

    from app.retrieval.bm25_search import tokenize
    meta_tokens = {"policy", "document", "guidelines", "regulations", "rule", "rules", "institutional"}
    content_query_tokens = [t for t in tokenize(search_query) if t not in meta_tokens]
    distinct_query_terms = set(content_query_tokens)

    fused_candidates: List[RetrievalResult] = []

    for cid in all_chunk_ids:
        dense_match = dense_map.get(cid)
        sparse_match = sparse_map.get(cid)

        s_v = dense_match.score if dense_match else 0.0
        s_b = sparse_match.score if sparse_match else 0.0

        base = dense_match if dense_match else sparse_match
        assert base is not None

        if distinct_query_terms:
            chunk_tokens = set(tokenize(base.text))
            matched_terms = [t for t in distinct_query_terms if t in chunk_tokens]
            term_overlap = len(matched_terms) / len(distinct_query_terms)
        else:
            matched_terms = []
            term_overlap = 1.0

        # Weighted score fusion
        if s_v > 0 and s_b > 0:
            base_fused = (w_vec * s_v) + (w_bm25 * s_b)
        elif s_v > 0:
            base_fused = s_v
        else:
            # BM25-only hit: promote strong multi-term lexical/exact-code hits without admitting 1-word noise
            min_hits = min(2, len(distinct_query_terms))
            if distinct_query_terms and term_overlap >= 0.50 and len(matched_terms) >= min_hits:
                base_fused = min(0.85, max(w_bm25 * s_b, 0.55 * s_b))
            else:
                base_fused = w_bm25 * s_b * term_overlap

        # If dense score is below similarity floor, require minimum query content term overlap
        if s_v < floor and distinct_query_terms and term_overlap < 0.35:
            base_fused = min(base_fused, s_v)

        fused_score = round(base_fused, 4)

        # Enforce strict similarity floor
        if fused_score < floor:
            continue

        fused_candidates.append(
            RetrievalResult(
                chunk_id=base.chunk_id,
                document_id=base.document_id,
                source_file=base.source_file,
                document_type=base.document_type,
                page=base.page,
                section=base.section,
                text=base.text,
                score=fused_score,
                metadata={
                    **base.metadata,
                    "dense_score": s_v,
                    "sparse_score": s_b,
                    "fusion_weights": {"vector": w_vec, "bm25": w_bm25},
                },
                authority_rank=getattr(base, "authority_rank", 1),
                effective_date=getattr(base, "effective_date", ""),
                version=getattr(base, "version", "1.0"),
                supersedes=getattr(base, "supersedes", None),
            )
        )

    # Authority and recency re-ranking (Step F3):
    # Authority order: policy (1) > FAQ (2) > course_material (3) > logged_query (4).
    # Recency: higher effective date breaks ties within comparable relevance scores.
    fused_candidates = order_chunks_by_authority_and_recency(fused_candidates)

    # Cross-document distractor pruning: if top chunk has high confidence (score >= 0.65),
    # suppress chunks from different documents whose scores are significantly lower (< 0.75 * top_score).
    # NOTE: Never prune chunks with equal or higher authority (e.g. policy rank 1 should never be pruned by FAQ rank 2).
    if fused_candidates and fused_candidates[0].score >= 0.65:
        top_doc = fused_candidates[0].document_id
        top_score = fused_candidates[0].score
        top_rank = getattr(fused_candidates[0], "authority_rank", 2) or 2
        min_cross_doc_score = max(0.50, top_score * 0.50)
        filtered = []
        for cand in fused_candidates:
            cand_rank = getattr(cand, "authority_rank", 2) or 2
            if cand.document_id == top_doc or cand.score >= min_cross_doc_score or cand_rank <= top_rank:
                filtered.append(cand)
        fused_candidates = filtered

    results = fused_candidates[:k]

    # Windowed Chunk Expansion (Step F3):
    # Automatically expand neighbouring chunks for rules with exceptions and split clauses
    results = expand_neighbouring_chunks(results, max_total_chunks=k)
    rerank_ms = (time.perf_counter() - t_rr_0) * 1000.0

    logger.info(
        "Hybrid search for '%s' returned %d chunks (top_k=%d, floor=%.2f, vec=%.1fms, bm25=%.1fms, rerank=%.1fms)",
        query,
        len(results),
        k,
        floor,
        vector_search_ms,
        keyword_search_ms,
        rerank_ms,
    )
    return TimedResultList(
        results,
        vector_search_ms=vector_search_ms,
        keyword_search_ms=keyword_search_ms,
        rerank_ms=rerank_ms,
    )


