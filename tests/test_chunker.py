"""Unit tests for document chunking module."""

import pytest

from app.ingestion.chunker import (
    ChunkRecord,
    chunk_document,
    chunk_documents,
    detect_section_header,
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
