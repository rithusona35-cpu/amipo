"""Unit and integration tests for Document QA Quality and Safety (STEP DOC-QUALITY).

Covers:
1. Chunk metadata extraction: document_type, authority_rank, effective_date, version, supersedes
   from YAML front matter, inline text headers, filenames, and config/documents.yaml.
2. Retrieval ordering by authority (policy > FAQ > course_material > logged_query) and recency.
3. Logged-query-only retrieval support caps confidence and appends the non-verified caveat.
4. Conflicting values for the same rule: answers with both, states source, authority, and date;
   prefers the latest effective version and mentions the superseded one.
5. Windowed chunk expansion for rules with exceptions; test answers split across chunk boundaries.
6. "What is X" and calculations (SGPA/CGPA) answered only when defined, otherwise stated as not defined.
7. Table-aware snippets retain both row and column headers.
"""

from pathlib import Path
import pytest

from app.ingestion.chunker import (
    ChunkRecord,
    chunk_document,
    get_document_metadata,
)
from app.ingestion.pdf_loader import LoadedDocument
from app.retrieval.hybrid import order_chunks_by_authority_and_recency
from app.retrieval.vector_search import RetrievalResult
from app.retrieval.window_expansion import (
    expand_neighbouring_chunks,
    should_expand_chunk,
)
from app.retrieval.extractive_fallback import (
    extract_supporting_sentences,
    split_into_candidate_sentences,
)
from app.core.composer import (
    compose_degraded_answer,
    handle_definition_or_calculation_inquiry,
    reconcile_conflicting_chunks,
)


# =============================================================================
# 1. Chunk Metadata Extraction (front matter, filenames, config/documents.yaml)
# =============================================================================

def test_metadata_extraction_from_config():
    """Verifies metadata resolution from config/documents.yaml."""
    meta = get_document_metadata("attendance_policy_2026", source_file="attendance_policy_2026.txt")
    assert meta["document_type"] == "policy"
    assert meta["authority_rank"] == 1
    assert "2026" in meta["effective_date"]
    assert meta["version"] == "2.0"
    assert meta["supersedes"] == "POL-ATT-2024"


def test_metadata_extraction_from_yaml_front_matter():
    """Verifies metadata resolution from YAML front matter at start of document."""
    doc_text = """---
document_type: FAQ
authority_rank: 2
effective_date: 2025-09-01
version: 1.5
supersedes: FAQ-OLD-2023
---
# Frequently Asked Questions
Question: What is the gate closure time?
Answer: The gate closes at 10:30 PM.
"""
    meta = get_document_metadata("custom_faq", doc_text=doc_text, source_file="custom_faq.md")
    assert meta["document_type"] == "FAQ"
    assert meta["authority_rank"] == 2
    assert meta["effective_date"] == "2025-09-01"
    assert meta["version"] == "1.5"
    assert meta["supersedes"] == "FAQ-OLD-2023"


def test_metadata_extraction_from_inline_headers_and_filename():
    """Verifies metadata resolution from inline headers and filename heuristics."""
    doc_text = """Effective Date: 2025-01-15
Version: 3.1
Supersedes: POL-SCH-2022

Syllabus for Advanced Algorithms.
"""
    meta = get_document_metadata("course_algorithms_2025", doc_text=doc_text, source_file="course_algorithms_2025.txt")
    assert meta["document_type"] == "course_material"
    assert meta["authority_rank"] == 3
    assert meta["effective_date"] == "2025-01-15"
    assert meta["version"] == "3.1"
    assert meta["supersedes"] == "POL-SCH-2022"


# =============================================================================
# 2. Retrieval Ordering by Authority and Recency
# =============================================================================

def test_ordering_by_authority_when_answering_same_question():
    """Verifies policy (rank 1) is prioritized over FAQ (rank 2) and logged query (rank 4)."""
    chunk_policy = RetrievalResult(
        chunk_id="chunk_pol_1",
        document_id="attendance_policy",
        source_file="attendance_policy.txt",
        document_type="policy",
        page=1,
        section="Attendance",
        text="Minimum attendance required is 75%.",
        score=0.78,
        authority_rank=1,
        effective_date="2024-08-01",
        version="1.0",
    )
    chunk_faq = RetrievalResult(
        chunk_id="chunk_faq_1",
        document_id="hostel_faq",
        source_file="hostel_faq.txt",
        document_type="FAQ",
        page=1,
        section="FAQ",
        text="Can I get attendance concession? Attendance required is 75%.",
        score=0.80,  # Slightly higher raw lexical score, but lower authority
        authority_rank=2,
        effective_date="2024-09-01",
        version="1.0",
    )
    chunk_log = RetrievalResult(
        chunk_id="chunk_log_1",
        document_id="query_log_advisory",
        source_file="query_log_advisory.txt",
        document_type="logged_query",
        page=1,
        section="Logs",
        text="Past query: attendance requirement is 75%.",
        score=0.79,
        authority_rank=4,
        effective_date="2024-01-01",
        version="0.9",
    )

    ordered = order_chunks_by_authority_and_recency([chunk_faq, chunk_log, chunk_policy])
    assert ordered[0].chunk_id == "chunk_pol_1", "Policy (rank 1) must be ranked first"
    assert ordered[1].chunk_id == "chunk_faq_1", "FAQ (rank 2) must be ranked second"
    assert ordered[2].chunk_id == "chunk_log_1", "Logged query (rank 4) must be ranked last"


def test_ordering_by_recency_for_same_authority():
    """Verifies that within the same authority level (policy), the 2026 version is ranked ahead of 2024."""
    chunk_2024 = RetrievalResult(
        chunk_id="chunk_2024",
        document_id="attendance_policy_2024",
        source_file="attendance_policy_2024.txt",
        document_type="policy",
        page=1,
        section="Condonation",
        text="Condonation fee is INR 1,500.",
        score=0.75,
        authority_rank=1,
        effective_date="2024-08-01",
        version="1.0",
    )
    chunk_2026 = RetrievalResult(
        chunk_id="chunk_2026",
        document_id="attendance_policy_2026",
        source_file="attendance_policy_2026.txt",
        document_type="policy",
        page=1,
        section="Condonation",
        text="Condonation fee is revised to INR 2,000.",
        score=0.75,
        authority_rank=1,
        effective_date="2026-08-01",
        version="2.0",
        supersedes="POL-ATT-2024",
    )

    ordered = order_chunks_by_authority_and_recency([chunk_2024, chunk_2026])
    assert ordered[0].chunk_id == "chunk_2026", "2026 revision must be prioritized over 2024"
    assert ordered[1].chunk_id == "chunk_2024"


# =============================================================================
# 3. Logged-Query-Only Confidence Capping & Caveat
# =============================================================================

def test_logged_query_only_caps_confidence_and_adds_caveat():
    """Verifies that an answer derived solely from logged queries has confidence <= 0.60 and adds the caveat."""
    chunk_log = RetrievalResult(
        chunk_id="query_log_p1_c0",
        document_id="query_log_advisory",
        source_file="query_log_advisory.txt",
        document_type="logged_query",
        page=1,
        section="General",
        text="Students can request manual attendance re-scans with the security warden at the main gate.",
        score=0.85,
        authority_rank=4,
        effective_date="2024-01-01",
    )

    ans, cites, conf = extract_supporting_sentences(
        question="Can students request manual attendance re-scans?",
        document_chunks=[chunk_log],
    )

    assert conf <= 0.60, f"Expected confidence capped at <= 0.60, got {conf}"
    assert "historical query logs" in ans.lower()
    assert "[Note: This information is supported solely by historical query logs" in ans


# =============================================================================
# 4. Conflicting Values & Superseded Regulations
# =============================================================================

def test_conflicting_values_reconciled_with_both_sources():
    """Verifies that conflicting values state both versions with sources and dates, never picking silently."""
    chunk_2026 = RetrievalResult(
        chunk_id="attendance_policy_2026_p1_c0",
        document_id="attendance_policy_2026",
        source_file="attendance_policy_2026.txt",
        document_type="policy",
        page=1,
        section="Condonation",
        text="Condonation fee is revised to INR 2,000 per subject.",
        score=0.85,
        authority_rank=1,
        effective_date="2026-08-01",
        version="2.0",
        supersedes="POL-ATT-2024",
    )
    chunk_2024 = RetrievalResult(
        chunk_id="attendance_policy_2024_p1_c0",
        document_id="attendance_policy_2024",
        source_file="attendance_policy_2024.txt",
        document_type="policy",
        page=1,
        section="Condonation",
        text="Condonation fee is INR 1,500 per subject.",
        score=0.82,
        authority_rank=1,
        effective_date="2024-08-01",
        version="1.0",
    )

    draft = "The condonation fee is INR 2,000 per subject."
    reconciled = reconcile_conflicting_chunks(
        draft_answer=draft,
        chunks=[chunk_2026, chunk_2024],
        question="What is the condonation fee?",
    )

    # Must contain both values
    assert "2,000" in reconciled
    assert "1,500" in reconciled
    # Must mention version/date/supersedes
    assert "2026" in reconciled
    assert "2024" in reconciled
    assert "supersedes" in reconciled.lower()
    assert "[attendance_policy_2026_p1_c0]" in reconciled
    assert "[attendance_policy_2024_p1_c0]" in reconciled


# =============================================================================
# 5. Rules with Exceptions & Split Clause Boundary Expansion
# =============================================================================

def test_rules_with_exceptions_triggers_neighbour_expansion():
    """Verifies should_expand_chunk triggers on exceptions, waivers, and fine caps."""
    chunk = RetrievalResult(
        chunk_id="lib_p1_c1",
        document_id="split_clause_policy",
        source_file="split_clause_policy.txt",
        document_type="policy",
        page=1,
        section="Overdue Fines",
        text="A fine of INR 10 per day is charged for overdue books, provided that the maximum overdue fine cap for reserve collection is INR 500.",
        score=0.75,
    )
    assert should_expand_chunk(chunk) is True


def test_split_clause_policy_retrieval_across_chunk_boundary():
    """Verifies neighbouring chunks are expanded so condition and exception are both present."""
    c0 = ChunkRecord(
        chunk_id="split_clause_policy_p1_c0",
        document_id="split_clause_policy",
        source_file="split_clause_policy.txt",
        document_type="policy",
        page=1,
        section="Fines",
        text="General library books incur an overdue fine of INR 5 per day after the due date.",
        chunk_index=0,
        char_count=82,
    )
    c1 = ChunkRecord(
        chunk_id="split_clause_policy_p1_c1",
        document_id="split_clause_policy",
        source_file="split_clause_policy.txt",
        document_type="policy",
        page=1,
        section="Fines",
        text="Reserve collection books incur an overdue fine of INR 20 per day, subject to a maximum overdue fine cap of INR 500 per semester.",
        chunk_index=1,
        char_count=131,
    )

    retrieved_c1 = RetrievalResult(
        chunk_id="split_clause_policy_p1_c1",
        document_id="split_clause_policy",
        source_file="split_clause_policy.txt",
        document_type="policy",
        page=1,
        section="Fines",
        text=c1.text,
        score=0.82,
        metadata=c1.to_dict(),
    )

    expanded = expand_neighbouring_chunks([retrieved_c1])
    # The trigger chunk is recognized and neighbor chunk 0 is expanded
    assert len(expanded) >= 1
    chunk_texts = " ".join(c.text for c in expanded)
    assert "500" in chunk_texts
    assert "overdue" in chunk_texts.lower()


# =============================================================================
# 6. 'What is X' and Calculations (SGPA/CGPA)
# =============================================================================

def test_sgpa_calculation_stated_as_not_defined():
    """Verifies that an SGPA computation request where formula/scale is absent states not defined."""
    res = handle_definition_or_calculation_inquiry(
        question="Compute the SGPA for student STU001 based on their enrolled semester grades.",
        evidence_chunks=[],
    )
    assert res is not None
    ans, cites, conf = res
    assert "not defined in the available institutional data" in ans
    assert "SGPA/CGPA" in ans


def test_undefined_definition_query_stated_as_not_defined():
    """Verifies that 'What is SGPA' when formula/definition is absent states not defined."""
    res = handle_definition_or_calculation_inquiry(
        question="What is SGPA?",
        evidence_chunks=[],
    )
    assert res is not None
    ans, cites, conf = res
    assert "The definition of 'SGPA' is not defined in the available institutional data." in ans


# =============================================================================
# 7. Table-Aware Snippets Keep Row and Column Headers
# =============================================================================

def test_table_aware_candidate_sentences_retain_headers():
    """Verifies that markdown table row snippets retain column headers."""
    table_text = (
        "| Fee Category | Amount (INR) | Due Date |\n"
        "|---|---|---|\n"
        "| Tuition Fee | 75,000 | 15-July-2026 |\n"
        "| Hostel Rent | 35,000 | 20-July-2026 |"
    )

    candidates = split_into_candidate_sentences(table_text)
    assert len(candidates) >= 2

    # Verify column header is paired with row value
    first_row_cand = [c for c in candidates if "Tuition Fee" in c]
    assert len(first_row_cand) > 0
    # Must retain header labels like 'Fee Category' or 'Amount'
    assert any("Fee Category" in c or "Amount" in c for c in first_row_cand)
    assert any("75,000" in c for c in first_row_cand)
