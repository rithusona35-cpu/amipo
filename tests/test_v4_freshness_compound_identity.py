"""V4.4–V4.7 Regression Suite: Freshness/Supersession, Compound Splitting, Grounding/Confidence, Collision-Free IDs."""

import shutil
from pathlib import Path
from types import SimpleNamespace
import pymupdf as fitz
import pytest

from app.core.composer import recover_grounded_prose_from_chunks
from app.core.query_spec import split_multi_intent_query
from app.database.query_templates import query_company_eligibility_check
from app.ingestion.chunker import chunk_documents
from app.ingestion.incremental import run_incremental_ingestion
from app.ingestion.pdf_loader import load_document
from app.retrieval.hybrid import order_chunks_by_authority_and_recency
from app.retrieval.vector_search import RetrievalResult


def test_v4_4_supersession_and_synthetic_policy_revisions():
    """Superseding active revision beats older superseded rule on current/2026 queries, while preserving historical and comparison views."""
    old_chunk = RetrievalResult(
        chunk_id="grant_rule_2024_p1_c0",
        document_id="grant_rule_2024",
        source_file="grant_rule_2024.txt",
        document_type="policy",
        page=1,
        section="Eligibility",
        text="Legacy Grant Policy POL-GR-2024 (Effective 2024-07-01): Stipend requires 75% attendance.",
        score=0.68,
        authority_rank=1,
        effective_date="2024-07-01",
        version="1.0",
        supersedes=None,
    )
    new_chunk = RetrievalResult(
        chunk_id="grant_rule_2026_p1_c0",
        document_id="grant_rule_2026",
        source_file="grant_rule_2026.txt",
        document_type="policy",
        page=1,
        section="Eligibility",
        text="Revised Grant Policy POL-GR-2026 (Effective 2026-08-01, Version 2.0): Supersedes POL-GR-2024. Stipend requires 68% attendance.",
        score=0.60,
        authority_rank=1,
        effective_date="2026-08-01",
        version="2.0",
        supersedes="POL-GR-2024",
    )

    ordered_current = order_chunks_by_authority_and_recency([old_chunk, new_chunk], query="What is the current grant attendance rule?")
    assert ordered_current[0].chunk_id == "grant_rule_2026_p1_c0"

    ordered_hist = order_chunks_by_authority_and_recency([old_chunk, new_chunk], query="What did the old 2024 grant rule require?")
    assert ordered_hist[0].chunk_id == "grant_rule_2024_p1_c0"


def test_v4_5_compound_splitting_and_context_preservation():
    """Verifies Failure 1 fix, contextual declarative sentence retention, and multi-policy conjunction splitting."""
    # Failure 1: STU\w+ must not match "students"
    p_fail1 = split_multi_intent_query("List the annual tuition fee and the number of students admitted")
    assert len(p_fail1) == 2

    # Contextual framing sentence before question must NOT be split into an orphan fragment
    p_ctx = split_multi_intent_query("Autumn 2026, no exception requested. What share of lectures keeps me exam eligible?")
    assert len(p_ctx) == 1
    assert "Autumn 2026" in p_ctx[0]

    # Separate multi-policy conjunction ("together with") splits cleanly
    p_multi = split_multi_intent_query("Give the Wednesday hostel return time together with the library security deposit.")
    assert len(p_multi) == 2

    # Anaphoric reference and personal pronouns stay unsplit
    p_stu = split_multi_intent_query("Check STU001 CGPA and the placement criteria for him")
    assert len(p_stu) == 1


def test_v4_6_citation_only_recovery_and_cutoff_disclosure():
    """Recovers prose when draft only contains citation tags, and discloses minimum CGPA cutoff on ineligible outcome."""
    mock_chunk = SimpleNamespace(
        chunk_id="pol_demo_p1_c1",
        document_id="pol_demo",
        text="Effective Date: 2026-08-01\nThe amended attendance policy takes effect starting from the Autumn 2026 semester.",
    )
    recovered = recover_grounded_prose_from_chunks("Which term first uses the amended attendance requirement?", [mock_chunk])
    assert "Autumn 2026" in recovered
    assert "[pol_demo_p1_c1]" in recovered

    # Company cutoff disclosure on ineligible company outcome (H15 pattern)
    qr = query_company_eligibility_check("STU003", "CoreMech Dynamics")
    from app.core.composer import compose_deterministic_answer
    ans, _ = compose_deterministic_answer(qr, "Is STU003 eligible for CoreMech Dynamics and what is its cutoff?")
    assert "6.5" in ans


def test_v4_7_collision_free_same_stem_pdf_and_csv(tmp_path):
    """Uploading/indexing same-stem .pdf and .csv produces distinct chunk_ids in ChromaDB and chunks.json."""
    docs = tmp_path / "docs"
    chroma = tmp_path / "chroma"
    manifest = tmp_path / "manifest.json"
    chunks_f = tmp_path / "chunks.json"
    docs.mkdir()

    # Create valid synthetic PDF named common_policy.pdf
    pdf_doc = fitz.open()
    pg = pdf_doc.new_page()
    pg.insert_text((72, 72), "Common Policy PDF Section 1\nMinimum laboratory safety quiz score is 82%.", fontsize=11)
    pdf_path = docs / "common_policy.pdf"
    pdf_doc.save(str(pdf_path))
    pdf_doc.close()

    # Create same-stem CSV named common_policy.csv
    csv_path = docs / "common_policy.csv"
    csv_path.write_text("item,value\nweekly_studio_quota_hours,16\n", encoding="utf-8")

    loaded_all = load_document(pdf_path) + load_document(csv_path)
    chunks = chunk_documents(loaded_all)
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids)), f"Collision detected in chunk IDs: {ids}"

    summary = run_incremental_ingestion(
        documents_dir=docs,
        persist_dir=chroma,
        collection_name="v4_7_collision_test",
        manifest_path=manifest,
        chunks_path=chunks_f,
    )
    assert summary["status"] == "success"
    assert summary["document_count"] == 2
    assert summary["chunk_count"] >= 2

    # Delete CSV only -> PDF chunks must remain completely intact
    csv_path.unlink()
    summary2 = run_incremental_ingestion(
        documents_dir=docs,
        persist_dir=chroma,
        collection_name="v4_7_collision_test",
        manifest_path=manifest,
        chunks_path=chunks_f,
    )
    assert summary2["document_count"] == 1
    assert summary2["chunk_count"] >= 1
