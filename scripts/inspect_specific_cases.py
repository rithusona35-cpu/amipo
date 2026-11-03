import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.orchestrator import default_retriever
from app.retrieval.hybrid import hybrid_search, order_chunks_by_authority_and_recency
from app.retrieval.vector_search import vector_search
from app.core.orchestrator import get_cached_bm25_index

bm25 = get_cached_bm25_index()

queries = [
    ("TC001", "What is the minimum attendance requirement to write end-semester exams according to regulations?"),
    ("TC006", "What is the one student one job rule in campus placements?"),
    ("TC078", "re-eval fee for exam paprs?"),
    ("TC083", "one studnt one jb rule?"),
    ("TC087", "What is the official threshold percentage for examination attendance eligibility?"),
]

for cid, q in queries:
    print(f"\n==================== {cid}: {q} ====================")
    vec_results = vector_search(q, top_k=10)
    print("--- DENSE VECTOR SEARCH TOP 5 ---")
    for r in vec_results[:5]:
        print(f"  {r.chunk_id:<30} score={r.score:.4f}")

    bm25_results = bm25.search(q, top_k=10) if bm25 else []
    print("--- BM25 TOP 5 ---")
    for r in bm25_results[:5]:
        print(f"  {r.chunk_id:<30} score={r.score:.4f}")

    default_res = default_retriever(q, top_k=10)
    print("--- DEFAULT RETRIEVER (CURRENT HYBRID) TOP 8 ---")
    for idx, r in enumerate(default_res[:8], 1):
        print(f"  {idx}. {r.chunk_id:<30} score={r.score:.4f} auth={getattr(r, 'authority_rank', 1)} date={getattr(r, 'effective_date', '')}")
