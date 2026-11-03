import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.ingestion.run_ingestion import load_cached_chunks
from app.retrieval.bm25_search import BM25Index
from app.retrieval.hybrid import hybrid_search
from app.retrieval.vector_search import vector_search


def test_query(question: str) -> None:
    print(f"\n==========================================")
    print(f"Query: '{question}'")
    print(f"==========================================")

    # 1. Vector Search
    print("\n--- Dense Vector Search Results (top 3) ---")
    vector_results = vector_search(query=question, top_k=3, similarity_floor=0.40)
    if not vector_results:
        print("  [No results above similarity floor]")
    for idx, r in enumerate(vector_results, 1):
        print(f"  [{idx}] Score: {r.score:.4f} | Source: {r.source_file} (Page {r.page}, Section: {r.section})")
        snippet = r.text.replace("\n", " ")
        if len(snippet) > 130:
            snippet = snippet[:130] + "..."
        print(f"      Snippet: {snippet}")

    # 2. Hybrid Search
    chunks = load_cached_chunks(settings.documents_dir.parent / "processed" / "chunks.json")
    if chunks:
        bm25 = BM25Index(chunks)
        print("\n--- Hybrid Search Results (top 3) ---")
        hybrid_results = hybrid_search(query=question, bm25_index=bm25, top_k=3, similarity_floor=0.40)
        for idx, r in enumerate(hybrid_results, 1):
            print(f"  [{idx}] Fused Score: {r.score:.4f} | Source: {r.source_file} (Page {r.page})")
            snippet = r.text.replace("\n", " ")
            if len(snippet) > 130:
                snippet = snippet[:130] + "..."
            print(f"      Snippet: {snippet}")


if __name__ == "__main__":
    test_query("what is the attendance requirement")
    test_query("what is the passing criteria for exams")
    test_query("what is the minimum CGPA required for placement eligibility")
    test_query("what is the recipe for baking brownies")  # Irrelevant query test
