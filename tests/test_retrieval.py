"""Comprehensive Test Suite for Vector, BM25, and Hybrid Retrieval Engines.

Verifies:
1. Attendance policy retrieval (75% minimum attendance rule and medical condonation fees).
2. Exam policy retrieval (theory passing standards and re-evaluation challenge rules).
3. Placement policy retrieval (Tier 1 dream company offers and interview drive regulations).
4. Missing-document queries (zero results returned above similarity floor).
5. Irrelevant queries (zero results returned above similarity floor).
6. Empty and whitespace queries (graceful fast return with 0 results).
7. Citation metadata integrity (source file, document ID, page, section, text snippet matching stored evidence).
8. Configuration respect: retrieval K and similarity floor enforcement.
"""

from pathlib import Path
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


@pytest.fixture(scope="session")
def cached_chunks():
    """Loads cached institutional chunks for BM25 and metadata assertions."""
    chunks_path = Path("data/processed/chunks.json")
    if not chunks_path.exists():
        run_pipeline()
    return load_cached_chunks(chunks_path)


@pytest.fixture(scope="session")
def bm25_index(cached_chunks):
    """Provides initialized BM25Index over institutional chunks."""
    return BM25Index(cached_chunks)


# =========================================================================
# 1. ATTENDANCE POLICY RETRIEVAL TESTS
# =========================================================================

def test_attendance_policy_retrieval_minimum_requirement(bm25_index):
    """Verifies that the 75% mandatory attendance rule is retrieved in top results."""
    query = "What is the mandatory minimum attendance percentage required for semester examinations?"
    results = hybrid_search(query=query, bm25_index=bm25_index, top_k=3, similarity_floor=0.35)

    assert len(results) > 0, "Expected at least 1 result for attendance policy query."
    top_texts = [r.text for r in results]
    found_75_percent = any("75%" in t and ("attendance" in t.lower() or "examination" in t.lower()) for t in top_texts)
    assert found_75_percent, f"75% attendance rule not found in top results: {top_texts}"
    assert all(r.score >= 0.35 for r in results)


def test_attendance_policy_condonation_and_fees(bm25_index):
    """Verifies retrieval of medical condonation thresholds (65%-74%) and fee schedules."""
    query = "What is the condonation fee for attendance between 65% and 75%?"
    results = hybrid_search(query=query, bm25_index=bm25_index, top_k=4, similarity_floor=0.35)

    assert len(results) > 0, "Expected at least 1 result for attendance condonation query."
    top_texts = [r.text for r in results]
    found_condonation = any("condonation" in t.lower() and ("65%" in t or "1,500" in t or "1500" in t or "2,000" in t or "2000" in t) for t in top_texts)
    assert found_condonation, f"Condonation threshold/fee not found in top results: {top_texts}"


# =========================================================================
# 2. EXAM POLICY RETRIEVAL TESTS
# =========================================================================

def test_exam_policy_retrieval_passing_standards(bm25_index):
    """Verifies retrieval of end-semester theory exam passing criteria."""
    query = "What is the passing criteria and minimum marks for theory end-semester examination?"
    results = hybrid_search(query=query, bm25_index=bm25_index, top_k=3, similarity_floor=0.35)

    assert len(results) > 0, "Expected at least 1 result for exam policy passing criteria."
    top_texts = [r.text for r in results]
    found_passing = any("passing" in t.lower() or "35%" in t or "40%" in t or "grade" in t.lower() for t in top_texts)
    assert found_passing, f"Passing standards not found in top results: {top_texts}"
    assert results[0].document_id in ("exam_policy", "academic_calendar_policy", "attendance_policy_2026")


def test_exam_policy_re_evaluation_challenge(bm25_index):
    """Verifies retrieval of answer script re-evaluation challenge guidelines and deadlines."""
    query = "What are the rules and deadlines for challenging answer scripts or re-evaluation of exam papers?"
    results = hybrid_search(query=query, bm25_index=bm25_index, top_k=3, similarity_floor=0.35)

    assert len(results) > 0, "Expected at least 1 result for exam re-evaluation query."
    top_texts = [r.text for r in results]
    found_reeval = any("re-evaluation" in t.lower() or "challenge" in t.lower() or "scripts" in t.lower() or "days" in t.lower() for t in top_texts)
    assert found_reeval, f"Re-evaluation guidelines not found in results: {top_texts}"


# =========================================================================
# 3. PLACEMENT POLICY RETRIEVAL TESTS
# =========================================================================

def test_placement_policy_retrieval_dream_tier_offers(bm25_index):
    """Verifies retrieval of placement salary tiers and Tier 1 dream company upgrade rules."""
    query = "What is the dream company offer criteria and salary tier in campus placement policy?"
    results = hybrid_search(query=query, bm25_index=bm25_index, top_k=3, similarity_floor=0.35)

    assert len(results) > 0, "Expected at least 1 result for placement policy dream offer query."
    top_texts = [r.text for r in results]
    found_dream = any("dream" in t.lower() or "tier 1" in t.lower() or "12" in t or "lpa" in t.lower() for t in top_texts)
    assert found_dream, f"Dream company criteria not found in results: {top_texts}"
    assert any(r.document_id == "placement_policy" for r in results)


def test_placement_policy_interview_code_of_conduct(bm25_index):
    """Verifies retrieval of placement interview attendance obligations and debarment rules."""
    query = "What are the regulations if a student registers for a company drive but misses the interview?"
    results = hybrid_search(query=query, bm25_index=bm25_index, top_k=3, similarity_floor=0.35)

    assert len(results) > 0, "Expected at least 1 result for placement attendance conduct query."
    top_texts = [r.text for r in results]
    found_conduct = any("placement" in t.lower() or "interview" in t.lower() or "drive" in t.lower() or "debarred" in t.lower() for t in top_texts)
    assert found_conduct, f"Placement conduct rules not found: {top_texts}"


# =========================================================================
# 4. MISSING-DOCUMENT & IRRELEVANT QUERIES TESTS
# =========================================================================

def test_missing_document_query_returns_zero_results(bm25_index):
    """Verifies queries concerning non-existent institutional policies return 0 results above similarity floor."""
    missing_queries = [
        "What are the scuba diving certification and submarine flight rules?",
        "What is the astronaut spaceflight mission and lunar orbit training policy?",
        "What are the nuclear reactor safety and uranium enrichment guidelines?",
    ]
    for q in missing_queries:
        # Check vector search
        v_results = vector_search(query=q, top_k=3, similarity_floor=0.35)
        assert len(v_results) == 0, f"Vector search returned ungrounded results for missing doc query: {q}"

        # Check hybrid search
        h_results = hybrid_search(query=q, bm25_index=bm25_index, top_k=3, similarity_floor=0.35)
        assert len(h_results) == 0, f"Hybrid search returned ungrounded results for missing doc query: {q}"


def test_irrelevant_query_excluded_by_similarity_floor(bm25_index):
    """Verifies that completely irrelevant out-of-domain queries return zero results above similarity floor."""
    irrelevant_queries = [
        "How do I make chocolate chip cookies at home?",
        "Who won the FIFA football world cup championship in 1994?",
        "What is the best motor oil for a V8 twin-turbo engine?",
    ]
    for q in irrelevant_queries:
        v_results = vector_search(query=q, top_k=5, similarity_floor=0.35)
        assert len(v_results) == 0, f"Expected 0 results above floor for irrelevant query '{q}', got {len(v_results)}"

        h_results = hybrid_search(query=q, bm25_index=bm25_index, top_k=5, similarity_floor=0.35)
        assert len(h_results) == 0, f"Expected 0 hybrid results for irrelevant query '{q}', got {len(h_results)}"


def test_empty_and_whitespace_query_handling(bm25_index):
    """Verifies empty and whitespace queries exit cleanly and return empty lists."""
    for empty_q in ["", "   ", "\t\n", None]:
        if empty_q is None:
            continue
        v_results = vector_search(query=empty_q, top_k=4)
        assert v_results == [], f"vector_search did not return empty list on '{empty_q}'"

        h_results = hybrid_search(query=empty_q, bm25_index=bm25_index, top_k=4)
        assert len(h_results) == 0, f"hybrid_search did not return empty list on '{empty_q}'"


# =========================================================================
# 5. CITATION METADATA INTEGRITY TESTS
# =========================================================================

def test_citation_metadata_integrity(cached_chunks, bm25_index):
    """Verifies that all retrieved results contain complete, valid metadata corresponding to actual stored evidence."""
    query = "What is the mandatory attendance requirement?"
    results = hybrid_search(query=query, bm25_index=bm25_index, top_k=4, similarity_floor=0.30)

    assert len(results) > 0
    cached_ids = {c.chunk_id for c in cached_chunks}

    for r in results:
        # 1. Chunk ID uniqueness and presence in stored evidence
        assert r.chunk_id in cached_ids, f"Retrieved chunk_id '{r.chunk_id}' is not in cached chunks!"

        # 2. Document ID and source file
        assert r.document_id, "Missing document_id in retrieval result"
        assert r.source_file, "Missing source_file in retrieval result"
        assert r.source_file.endswith((".pdf", ".txt", ".md", ".csv"))

        # 3. Page number and section
        assert r.page >= 1, f"Invalid page number {r.page}"
        assert isinstance(r.section, str) and len(r.section) > 0, "Missing section metadata"

        # 4. Text integrity
        assert isinstance(r.text, str) and len(r.text) > 0, "Empty chunk text"

        # 5. Score threshold
        assert r.score >= 0.30, f"Result score {r.score} fell below requested similarity floor 0.30"

        # 6. Citation format
        citation = r.to_citation_dict()
        assert "record_id" in citation
        assert "snippet" in citation
        assert citation["record_id"] == f"{r.document_id}:{r.chunk_id}"
        assert citation["snippet"] == r.text


# =========================================================================
# 6. BM25 & HYBRID FUSION ISOLATED TESTS
# =========================================================================

def test_bm25_search_keyword_precision(bm25_index):
    """Verifies BM25 sparse retrieval on exact keyword matches."""
    query = "condonation fee 1500"
    results = bm25_index.search(query=query, top_k=3)

    assert len(results) > 0
    assert any("1,500" in r.text or "1500" in r.text or "condonation" in r.text.lower() for r in results)


def test_hybrid_search_fusion(bm25_index):
    """Verifies hybrid search fuses dense and sparse signals with proper weights and bounds."""
    query = "What is the passing criteria for theory end-semester examination?"
    results = hybrid_search(
        query=query,
        bm25_index=bm25_index,
        top_k=3,
        similarity_floor=0.35,
        vector_weight=0.70,
        bm25_weight=0.30,
    )

    assert len(results) > 0
    top_result = results[0]
    assert "35%" in top_result.text or "40%" in top_result.text or "examination" in top_result.text.lower()
    assert "dense_score" in top_result.metadata
    assert "sparse_score" in top_result.metadata
    assert len(results) <= 3
