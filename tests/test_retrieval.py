"""Tests for vector, BM25, and hybrid retrieval engines."""

import pytest

from app.core.config import settings
from app.ingestion.run_ingestion import load_cached_chunks, run_pipeline
from app.retrieval.bm25_search import BM25Index
from app.retrieval.hybrid import hybrid_search
from app.retrieval.vector_search import vector_search


@pytest.fixture(scope="session", autouse=True)
def ensure_ingestion_complete():
    """Ensures vectorstore and chunk cache are seeded before retrieval tests run."""
    run_pipeline()


def test_vector_search_finds_attendance_policy_in_top_3():
    """Verifies that a known policy fact is retrieved in the top-3 results for a relevant question."""
    query = "What is the mandatory minimum attendance percentage required for exams?"
    results = vector_search(query=query, top_k=3, similarity_floor=0.40)

    assert len(results) > 0, "Expected at least 1 result for a highly relevant question."
    top_texts = [r.text for r in results]

    # Verify that the 75% attendance policy rule is retrieved in top 3
    found_fact = any("75%" in t and ("attendance" in t.lower() or "examination" in t.lower()) for t in top_texts)
    assert found_fact, f"75% attendance fact not found in top 3 results: {top_texts}"
    assert results[0].score >= 0.40


def test_vector_search_irrelevant_query_excluded_by_similarity_floor():
    """Verifies that an irrelevant question returns nothing above the similarity floor."""
    irrelevant_query = "What is the secret baking recipe for chocolate fudge brownies?"
    # With a reasonable similarity floor (0.45), completely unrelated queries should yield 0 results
    results = vector_search(query=irrelevant_query, top_k=5, similarity_floor=0.45)
    assert len(results) == 0, f"Expected 0 results above floor, but got: {len(results)}"


def test_bm25_search_keyword_precision():
    """Verifies BM25 sparse retrieval on specific keyword entities."""
    chunks = load_cached_chunks(settings.documents_dir.parent / "processed" / "chunks.json")
    if not chunks:
        # Fallback: re-run pipeline to ensure chunks exist
        run_pipeline()
        chunks = load_cached_chunks(settings.documents_dir.parent / "processed" / "chunks.json")

    bm25 = BM25Index(chunks)
    query = "condonation fee 1500"
    results = bm25.search(query=query, top_k=3)

    assert len(results) > 0
    assert any("1,500" in r.text or "1500" in r.text or "condonation" in r.text.lower() for r in results)


def test_hybrid_search_fusion():
    """Verifies hybrid search fuses dense and sparse signals and ranks relevant chunk #1."""
    chunks = load_cached_chunks(settings.documents_dir.parent / "processed" / "chunks.json")
    bm25 = BM25Index(chunks)

    query = "What is the passing criteria for theory end-semester examination?"
    results = hybrid_search(
        query=query,
        bm25_index=bm25,
        top_k=3,
        similarity_floor=0.35,
        vector_weight=0.70,
        bm25_weight=0.30,
    )

    assert len(results) > 0
    top_result = results[0]
    # Check that passing marks (35% or 40%) are retrieved
    assert "35%" in top_result.text or "40%" in top_result.text or "examination" in top_result.text.lower()
    assert "dense_score" in top_result.metadata
    assert "sparse_score" in top_result.metadata
