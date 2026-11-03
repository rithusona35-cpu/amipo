import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.core.orchestrator import get_cached_bm25_index
from app.retrieval.vector_search import vector_search
from app.retrieval.hybrid import order_chunks_by_authority_and_recency
from app.retrieval.window_expansion import expand_neighbouring_chunks

bm25 = get_cached_bm25_index()
query = "What is the curfew timing for undergraduates?"
k = 3
floor = 0.30
w_vec = 0.70
w_bm25 = 0.30

# Normalize query
from app.core.normalize import normalize_query_text
search_query = normalize_query_text(query)
print("search_query:", search_query)

dense_results = vector_search(query=search_query, top_k=max(k * 3, 10), similarity_floor=max(0.0, floor - 0.20))
sparse_results = bm25.search(query=search_query, top_k=max(k * 3, 10), min_score=0.0)

print("\n--- 1. Dense candidates ---")
for r in dense_results[:5]:
    print(r.chunk_id, r.score)

print("\n--- 2. Sparse candidates ---")
for r in sparse_results[:5]:
    print(r.chunk_id, r.score)

dense_map = {r.chunk_id: r for r in dense_results}
sparse_map = {r.chunk_id: r for r in sparse_results}
all_chunk_ids = set(dense_map.keys()).union(set(sparse_map.keys()))

from app.retrieval.vector_search import RetrievalResult
fused_candidates = []
for cid in all_chunk_ids:
    d = dense_map.get(cid)
    s = sparse_map.get(cid)
    sv = d.score if d else 0.0
    sb = s.score if s else 0.0
    if sv > 0 and sb > 0:
        base_fused = (w_vec * sv) + (w_bm25 * sb)
    else:
        base_fused = max(sv, sb)
    fused_score = round(max(base_fused, sv, sb), 4)
    if fused_score < floor:
        continue
    base = d if d else s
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
            metadata={**base.metadata, "dense_score": sv, "sparse_score": sb},
            authority_rank=getattr(base, "authority_rank", 1),
            effective_date=getattr(base, "effective_date", ""),
            version=getattr(base, "version", "1.0"),
            supersedes=getattr(base, "supersedes", None),
        )
    )

print("\n--- 3. Fused candidates (before sort) ---")
for c in fused_candidates:
    if "hostel" in c.chunk_id:
        print(c.chunk_id, "score:", c.score, "auth:", c.authority_rank, "date:", c.effective_date)

fused_candidates = order_chunks_by_authority_and_recency(fused_candidates)
print("\n--- 4. After order_chunks_by_authority_and_recency ---")
for c in fused_candidates[:6]:
    print(c.chunk_id, "score:", c.score, "auth:", c.authority_rank, "date:", c.effective_date)

# Cross-doc filter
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

print("\n--- 5. After cross-doc prune ---")
for c in fused_candidates[:6]:
    print(c.chunk_id, "score:", c.score)

results = fused_candidates[:k]
print("\n--- 6. Sliced top_k ---")
for c in results:
    print(c.chunk_id, "score:", c.score)

results = expand_neighbouring_chunks(results)
print("\n--- 7. After expand_neighbouring_chunks ---")
for c in results:
    print(c.chunk_id, "score:", c.score)

