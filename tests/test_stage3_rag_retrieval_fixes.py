"""Regression tests for Stage 3: nominal-roll isolation, hybrid toggle, BM25 fusion, and paraphrase retrieval."""

from pathlib import Path
from unittest.mock import patch

from app.core.config import settings
from app.core.orchestrator import default_retriever, answer_question
from app.ingestion.chunker import ChunkRecord
from app.ingestion.pdf_loader import is_excluded_from_policy_rag
from app.models.schemas import AskRequest
from app.retrieval.bm25_search import BM25Index
from app.retrieval.hybrid import hybrid_search
from app.retrieval.vector_search import RetrievalResult


def test_nominal_roll_pdfs_excluded_from_policy_rag():
    """Bulk nominal roll files must be excluded from policy Chroma/BM25 ingestion."""
    assert is_excluded_from_policy_rag("First_year_UG_Admitted_Students_Nominal_Roll_2026_-_2027_SYNTHETIC_10500.pdf")
    assert is_excluded_from_policy_rag("Second_year_UG_Students_Nominal_Roll_2026_-_2027_SYNTHETIC.pdf")
    assert not is_excluded_from_policy_rag("attendance_policy_2026.txt")
    assert not is_excluded_from_policy_rag("hostel_policy.pdf")


def test_default_retriever_honors_hybrid_search_enabled(monkeypatch):
    """default_retriever must call hybrid_search only when hybrid_search.enabled is True."""
    fake_chunk = RetrievalResult(
        chunk_id="hostel_faq_p1_c0",
        document_id="hostel_faq",
        source_file="hostel_faq.txt",
        document_type="faq",
        page=1,
        section="Curfew",
        text="Weekday hostel curfew is 21:30.",
        score=0.80,
    )
    monkeypatch.setitem(settings.raw["retrieval"]["hybrid_search"], "enabled", False)
    assert settings.hybrid_search_enabled is False

    with patch("app.core.orchestrator.hybrid_search") as mock_h, patch("app.core.orchestrator.vector_search", return_value=[fake_chunk]) as mock_v:
        out = default_retriever("hostel curfew", top_k=3)
        assert mock_h.call_count == 0
        assert mock_v.call_count == 1
        assert len(out) == 1

    monkeypatch.setitem(settings.raw["retrieval"]["hybrid_search"], "enabled", True)
    assert settings.hybrid_search_enabled is True
    with patch("app.core.orchestrator.hybrid_search", return_value=[fake_chunk]) as mock_h, patch("app.core.orchestrator.vector_search") as mock_v:
        out = default_retriever("hostel curfew", top_k=3)
        assert mock_h.call_count == 1
        assert len(out) == 1


def test_bm25_only_exact_code_match_survives_floor_without_admitting_missing_noise():
    """Exact lexical/code BM25-only hits pass similarity floor when query terms align cleanly."""
    chunks = [
        ChunkRecord(
            chunk_id="att_2024_c1",
            document_id="attendance_policy_2024",
            source_file="attendance_policy_2024.txt",
            document_type="policy",
            page=1,
            section="Code",
            text="Policy POL-ATT-2024 specifies a 75% mandatory attendance threshold for regular students.",
            chunk_index=1,
            char_count=86,
        ),
        ChunkRecord(
            chunk_id="hostel_c1",
            document_id="hostel_policy",
            source_file="hostel_policy.pdf",
            document_type="policy",
            page=1,
            section="Rules",
            text="Hostel residents must follow quiet hours after 22:00 and follow discipline policy.",
            chunk_index=1,
            char_count=83,
        ),
        ChunkRecord(
            chunk_id="exam_c1",
            document_id="exam_policy",
            source_file="exam_policy.pdf",
            document_type="policy",
            page=1,
            section="Grading",
            text="Theory courses require continuous assessment and end-semester exams.",
            chunk_index=1,
            char_count=68,
        ),
        ChunkRecord(
            chunk_id="cal_c1",
            document_id="academic_calendar_policy",
            source_file="academic_calendar_policy.pdf",
            document_type="policy",
            page=1,
            section="Schedule",
            text="The academic semester prescribes ninety instructional working days.",
            chunk_index=1,
            char_count=66,
        ),
        ChunkRecord(
            chunk_id="place_c1",
            document_id="placement_policy",
            source_file="placement_policy.pdf",
            document_type="policy",
            page=1,
            section="Drives",
            text="Placement drives follow the one student one job eligibility tier guideline.",
            chunk_index=1,
            char_count=75,
        ),
        ChunkRecord(
            chunk_id="fee_c1",
            document_id="fee_structure_2026",
            source_file="fee_structure_2026.txt",
            document_type="policy",
            page=1,
            section="Tuition",
            text="Annual tuition and caution deposit schedules are published by registrar office.",
            chunk_index=1,
            char_count=79,
        ),
    ]
    bm25 = BM25Index(chunks)

    # Simulate dense vector search missing the exact policy code completely
    with patch("app.retrieval.hybrid.vector_search", return_value=[]):
        hits = hybrid_search("POL-ATT-2024 attendance threshold", bm25_index=bm25, top_k=3, similarity_floor=0.45)
        assert any(h.chunk_id == "att_2024_c1" for h in hits)

        # Unrelated query with only generic 'policy' overlap must stay blocked
        misses = hybrid_search("nuclear reactor enrichment policy", bm25_index=bm25, top_k=3, similarity_floor=0.45)
        assert misses == []


def test_high_similarity_semantic_paraphrase_not_falsely_refused():
    """A high-score semantic match (>= 0.48) without exact literal keyword must NOT be dropped."""
    paraphrase_chunk = RetrievalResult(
        chunk_id="hostel_faq_p1_c0",
        document_id="hostel_faq",
        source_file="hostel_faq.txt",
        document_type="faq",
        page=1,
        section="Timings",
        text="Weekday hostel curfew is strictly 21:30 for undergraduate residents.",
        score=0.64,
    )
    # Query intentionally uses words not verbatim in chunk text ('evening gate lock closing')
    resp = answer_question(
        AskRequest(question="What is the evening gate lock closing schedule in residence halls?"),
        retriever_fn=lambda q, k: [paraphrase_chunk],
    )
    assert resp.confidence > 0.0
    assert len(resp.sources) >= 1
