"""Unit tests for document chunking module.

Verifies:
1. ChunkRecord schema integrity and metadata preservation.
2. Section header detection across patterns.
3. Overlapping paragraph and large text splitting.
4. Heading-aware chunking and section propagation.
5. Markdown table boundary and column preservation.
6. Chunk ID stability, uniqueness, and document identifier preservation.
7. Graceful handling of empty documents.
"""

from pathlib import Path
import pytest

from app.ingestion.chunker import (
    ChunkRecord,
    chunk_document,
    chunk_documents,
    detect_section_header,
    is_markdown_table,
    chunk_markdown_table,
    split_large_text,
)
from app.ingestion.pdf_loader import LoadedDocument


def test_chunk_record_schema():
    """Verifies that ChunkRecord satisfies the exact schema specification."""
    record = ChunkRecord(
        chunk_id="doc1_p1_c0",
        document_id="doc1",
        source_file="doc1.pdf",
        document_type="pdf",
        page=1,
        section="Attendance Rules",
        text="Sample text for testing",
        chunk_index=0,
        char_count=23,
    )
    d = record.to_dict()
    required_keys = {
        "chunk_id",
        "document_id",
        "source_file",
        "document_type",
        "page",
        "section",
        "text",
        "chunk_index",
        "char_count",
    }
    assert required_keys.issubset(d.keys())
    assert d["char_count"] == len(d["text"])


def test_detect_section_header():
    """Verifies recognition of various header patterns."""
    assert detect_section_header("# Academic Regulations") == "Academic Regulations"
    assert (
        detect_section_header("1. Mandatory Minimum Attendance:")
        == "1. Mandatory Minimum Attendance"
    )
    assert (
        detect_section_header("Section 3: Grading Scale")
        == "Section 3: Grading Scale"
    )
    assert detect_section_header("Regular sentence without heading.") is None


def test_split_large_text():
    """Verifies splitting long text with overlap and boundary preservation."""
    sample_text = "Word " * 120  # ~600 chars
    parts = split_large_text(sample_text, max_size=200, overlap=40)
    assert len(parts) > 1
    for part in parts:
        assert len(part) <= 220  # bounded by max_size (+ small word boundary leeway)


def test_chunk_document_heading_awareness():
    """Verifies section propagation and chunk generation across multiple sections."""
    doc_text = (
        "1. Minimum Attendance Policy:\n"
        "Students must maintain 75% attendance in all courses.\n\n"
        "2. Medical Condonation:\n"
        "Students between 65% and 74% can request medical condonation.\n\n"
        "3. Detention Criteria:\n"
        "Students below 65% attendance are detained."
    )
    doc = LoadedDocument(
        document_id="policy_test",
        source_file="policy_test.pdf",
        document_type="pdf",
        page=1,
        text=doc_text,
    )

    chunks = chunk_document(doc, chunk_size=200, chunk_overlap=30)
    assert len(chunks) >= 3

    # Check sections
    sections = [c.section for c in chunks]
    assert any("Attendance" in s for s in sections)
    assert any("Medical" in s or "Detention" in s for s in sections)

    # Check IDs and sequential chunk_index
    for i, chunk in enumerate(chunks):
        assert chunk.chunk_index == i
        assert chunk.chunk_id == f"policy_test_p1_c{i}"
        assert chunk.char_count == len(chunk.text)


def test_chunk_preserves_document_id_and_filename():
    """Verifies every chunk retains the original document identifier, source filename, and page number."""
    doc = LoadedDocument(
        document_id="placement_policy_2024",
        source_file="placement_policy_2024.pdf",
        document_type="pdf",
        page=3,
        text="Placement Drive Procedures:\nAll students must register in advance for campus interview rounds.",
    )
    chunks = chunk_document(doc, chunk_size=300, chunk_overlap=50)
    assert len(chunks) > 0
    for c in chunks:
        assert c.document_id == "placement_policy_2024"
        assert c.source_file == "placement_policy_2024.pdf"
        assert c.page == 3
        assert c.document_type == "policy"
        assert c.chunk_id.startswith("placement_policy_2024_p3_c")


def test_chunk_id_stability_and_uniqueness():
    """Verifies chunk IDs are strictly unique, stable, and deterministic."""
    docs = [
        LoadedDocument(
            document_id="doc_alpha",
            source_file="doc_alpha.pdf",
            document_type="pdf",
            page=1,
            text="Section 1: Academic Calendar.\nTerm dates from August to December.",
        ),
        LoadedDocument(
            document_id="doc_alpha",
            source_file="doc_alpha.pdf",
            document_type="pdf",
            page=2,
            text="Section 2: Examination Schedule.\nMid-term exams commence in October.",
        ),
        LoadedDocument(
            document_id="doc_beta",
            source_file="doc_beta.pdf",
            document_type="pdf",
            page=1,
            text="Section 1: Hostel Rules.\nHostel curfew is strictly 8:30 PM.",
        ),
    ]
    chunks = chunk_documents(docs, chunk_size=200, chunk_overlap=30)
    chunk_ids = [c.chunk_id for c in chunks]
    assert len(chunk_ids) == len(set(chunk_ids)), f"Duplicate chunk IDs found: {chunk_ids}"
    assert "doc_alpha_p1_c0" in chunk_ids
    assert "doc_alpha_p2_c0" in chunk_ids
    assert "doc_beta_p1_c0" in chunk_ids


def test_markdown_table_chunking_preserves_headers():
    """Verifies markdown tables retain column headers on all split chunks."""
    table_text = (
        "| Course Code | Course Name | Credits | Minimum Pass Marks |\n"
        "| :--- | :--- | :---: | :---: |\n"
        "| CS101 | Intro to Programming | 4 | 40 |\n"
        "| CS201 | Data Structures | 4 | 40 |\n"
        "| CS301 | Database Systems | 4 | 40 |\n"
        "| CS302 | Operating Systems | 4 | 40 |\n"
        "| CS401 | Computer Networks | 3 | 40 |"
    )
    assert is_markdown_table(table_text)
    table_chunks = chunk_markdown_table(table_text, max_size=150)
    assert len(table_chunks) >= 2
    for chunk in table_chunks:
        lines = chunk.strip().split("\n")
        assert len(lines) >= 3
        assert "Course Code" in lines[0]
        assert "---" in lines[1]


def test_chunk_empty_document():
    """Verifies graceful handling of empty documents."""
    doc = LoadedDocument(
        document_id="empty",
        source_file="empty.pdf",
        document_type="pdf",
        page=1,
        text="",
    )
    chunks = chunk_document(doc)
    assert chunks == []
