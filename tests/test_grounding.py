"""Unit and integration tests for evidence-grounding pipeline and explainable confidence scoring.

Verifies:
1. Valid citations: document chunks and database record citations are accepted and formatted.
2. Fabricated record IDs: non-existent document or database citations trigger the standard fallback.
3. Incorrect snippets: factual numbers or proper names not present in evidence trigger the standard fallback; snippets are verbatim substrings <= 300 chars.
4. Missing citations: substantive factual claims without citations trigger the standard fallback.
5. Empty retrieval: empty evidence bundle triggers the standard fallback with zero sources.
6. SQL evidence: pure tabular SQL execution produces valid citations and calculated confidence.
7. Hybrid evidence: cross-referencing document policy and database record produces cited joint answer.
8. Unsupported questions: out-of-scope inquiries short-circuit with zero LLM calls and 0.0 confidence.
"""

from unittest.mock import MagicMock
import pytest

from app.core.orchestrator import answer_question
from app.grounding.confidence import compute_confidence_score
from app.grounding.validator import (
    STANDARD_INSUFFICIENT_EVIDENCE_MSG,
    extract_citations,
    validate_grounding,
)
from app.models.schemas import AskRequest, AskResponse, SourceCitation


# =============================================================================
# 1. Valid Citations
# =============================================================================

def test_extract_citations():
    """Verifies regex correctly extracts bracketed record_ids."""
    text = (
        "Students need 75% attendance [attendance_policy:chunk_1]. "
        "STU001 has 9.4 CGPA [students_by_cgpa:row_1]. "
        "Also see [attendance_policy:chunk_1]."  # duplicate test
    )
    citations = extract_citations(text)
    assert citations == ["attendance_policy:chunk_1", "students_by_cgpa:row_1"]


def test_validate_grounding_accepts_valid_citations():
    """Verifies that answers citing legitimate evidence are accepted and citations formatted."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
        "students_table:row_1": "STU001, Aarav Sharma, CGPA: 9.4",
    }
    draft = "STU001 has 9.4 CGPA [students_table:row_1] and attendance is 75% [attendance_policy:p1_c0]."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is True
    assert res.final_answer == draft
    assert len(res.validated_citations) == 2
    assert res.validated_citations[0].record_id == "students_table:row_1"
    assert res.validated_citations[0].snippet == "STU001, Aarav Sharma, CGPA: 9.4"
    assert res.validated_citations[1].record_id == "attendance_policy:p1_c0"
    assert res.validated_citations[1].snippet == "Minimum attendance required is 75%."


def test_validate_grounding_document_chunks_resolved():
    """Verifies document chunk citations with canonical naming resolve to valid sources."""
    evidence = {
        "academic_calendar_policy_p1_c1": "Instructional working days: Minimum 90 instructional working days per semester.",
        "exam_policy_p1_c2": "A student must secure a minimum of 35% in the end-semester theory exam.",
    }
    draft = (
        "Each semester requires at least 90 instructional working days [academic_calendar_policy_p1_c1] "
        "and 35% passing mark in theory exams [exam_policy_p1_c2]."
    )
    res = validate_grounding(draft, evidence)
    assert res.is_valid is True
    assert len(res.validated_citations) == 2
    assert any(c.record_id == "academic_calendar_policy_p1_c1" for c in res.validated_citations)
    assert any(c.record_id == "exam_policy_p1_c2" for c in res.validated_citations)


# =============================================================================
# 2. Fabricated Record IDs
# =============================================================================

def test_validate_grounding_rejects_hallucinated_citation():
    """Verifies that an answer citing a non-existent record_id is discarded."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
    }
    # LLM hallucinates an ID that wasn't in evidence
    draft = "The minimum attendance is 75% [attendance_policy:p1_c0], and exam fees are 200 [fake_doc:chunk_99]."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "fake_doc:chunk_99" in str(res.rejection_reason)


def test_validate_grounding_rejects_fabricated_database_record_id():
    """Verifies that hallucinated SQL table primary keys trigger standard fallback."""
    evidence = {
        "v_students:STU001": "Student STU001: Aarav Sharma, CGPA: 9.4",
    }
    draft = "STU999 has a CGPA of 9.9 [v_students:STU999_FABRICATED]."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "STU999_FABRICATED" in str(res.rejection_reason)


# =============================================================================
# 3. Incorrect Snippets & Ungrounded Factual Claims
# =============================================================================

def test_validate_grounding_rejects_ungrounded_numbers():
    """Verifies that factual numbers not present in supporting evidence cause rejection."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
    }
    # Answer invents '99.5%' which is not in evidence
    draft = "Under the attendance policy, a student needs 99.5% attendance [attendance_policy:p1_c0]."

    res = validate_grounding(draft, evidence, is_code_computed=False)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert "Number '99.5%'" in str(res.rejection_reason) or "not grounded" in str(res.rejection_reason)


def test_validate_grounding_rejects_ungrounded_proper_entities():
    """Verifies that proper names not present in supporting evidence cause rejection."""
    evidence = {
        "v_students:STU001": "Student STU001: Aarav Sharma, Department: Computer Science, CGPA: 9.4.",
    }
    # Answer invents an external institution name
    draft = "Aarav Sharma has CGPA 9.4 [v_students:STU001] and transferred to Stanford University."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert "Stanford" in str(res.rejection_reason) or "not grounded" in str(res.rejection_reason)


def test_source_citation_snippet_is_verbatim_and_capped():
    """Verifies that formatted source citations extract verbatim evidence substrings capped at 300 chars."""
    long_text = "Policy Clause: " + ("A" * 400)
    evidence = {"test_doc_p1_c1": long_text}
    draft = "As stated in the regulations [test_doc_p1_c1]."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is True
    assert len(res.validated_citations) == 1
    citation = res.validated_citations[0]
    assert len(citation.snippet) <= 300
    assert citation.snippet == long_text[:300]
    assert citation.snippet in long_text


# =============================================================================
# 4. Missing Citations
# =============================================================================

def test_validate_grounding_rejects_uncited_claims():
    """Verifies that factual claims made without any citations are rejected."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
    }
    draft = "Students must maintain 75% attendance to write the final examination."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "without citations" in str(res.rejection_reason)


# =============================================================================
# 5. Empty Retrieval
# =============================================================================

def test_validate_grounding_rejects_empty_evidence_bundle():
    """Verifies that empty evidence bundle produces fallback even if model drafted an answer."""
    empty_evidence = {}
    draft = "The minimum attendance is 75% [attendance_policy_p1_c1]."

    res = validate_grounding(draft, empty_evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "zero evidence" in str(res.rejection_reason).lower()


def test_validate_grounding_accepts_standard_refusal():
    """Verifies that standard refusal statement is accepted without rejection."""
    evidence = {"attendance_policy:p1_c0": "Minimum attendance required is 75%."}
    draft = "I could not find sufficient information in the available institutional data."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is True
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []


# =============================================================================
# 6. SQL Evidence Pipeline
# =============================================================================

def test_sql_evidence_grounding_and_confidence():
    """Verifies SQL evidence bundle citations and deterministic confidence scoring."""
    evidence = {
        "student_by_id:row_1": "Student STU001 (Aarav Sharma), CGPA: 9.4, Department: Computer Science, Status: Active",
    }
    draft = "The CGPA of student STU001 (Aarav Sharma) is 9.4 in Computer Science [student_by_id:row_1]."

    res = validate_grounding(draft, evidence, is_code_computed=True)
    assert res.is_valid is True
    assert len(res.validated_citations) == 1
    assert res.validated_citations[0].record_id == "student_by_id:row_1"
    assert "9.4" in res.validated_citations[0].snippet

    score = compute_confidence_score(
        supporting_sources_count=1,
        k_expected=1,
        sql_valid=True,
        is_grounded=True,
        has_sql=True,
        has_docs=False,
    )
    assert score >= 0.90


# =============================================================================
# 7. Hybrid Evidence Pipeline
# =============================================================================

def test_hybrid_evidence_grounding_and_confidence():
    """Verifies cross-referencing document chunks and SQL records in hybrid evidence."""
    evidence = {
        "v_students:STU001": "Student STU001 (Aarav Sharma), CGPA: 9.4, Department: Computer Science.",
        "placement_policy_p1_c2": "Tier 1 (Dream Companies): Annual CTC greater than or equal to INR 12.0 Lakhs Per Annum (LPA).",
    }
    draft = (
        "Student STU001 has a CGPA of 9.4 [v_students:STU001] and satisfies the placement criteria "
        "for Tier 1 Dream companies offering CTC >= 12.0 LPA [placement_policy_p1_c2]."
    )

    res = validate_grounding(draft, evidence, is_code_computed=True)
    assert res.is_valid is True
    assert len(res.validated_citations) == 2
    rec_ids = [c.record_id for c in res.validated_citations]
    assert "v_students:STU001" in rec_ids
    assert "placement_policy_p1_c2" in rec_ids

    score = compute_confidence_score(
        avg_similarity=0.85,
        supporting_sources_count=2,
        k_expected=2,
        sql_valid=True,
        is_grounded=True,
        has_sql=True,
        has_docs=True,
    )
    assert 0.85 <= score <= 1.0


# =============================================================================
# 8. Unsupported Questions (Zero LLM Calls & 0.0 Confidence)
# =============================================================================

def test_unsupported_questions_never_call_llm():
    """Verifies that out-of-scope queries short-circuit immediately without invoking the LLM."""
    mock_llm = MagicMock()
    mock_llm.generate.side_effect = AssertionError("LLM was invoked on an unsupported query!")

    req = AskRequest(question="What is the capital of France?")
    resp = answer_question(req, llm_client=mock_llm)

    # LLM must not have been called
    assert mock_llm.generate.call_count == 0

    # Must return safe refusal with zero confidence and zero sources
    assert resp.confidence == 0.0
    assert resp.sources == []
    assert (
        STANDARD_INSUFFICIENT_EVIDENCE_MSG in resp.answer
        or "outside the scope" in resp.answer.lower()
        or "not find sufficient" in resp.answer.lower()
    )


# =============================================================================
# 9. Documented Confidence Formula Tests
# =============================================================================

def test_confidence_formula_heuristic():
    """Verifies explainable confidence score calculation against documented formula."""
    # Test ungrounded answer gets 0.0
    assert compute_confidence_score(avg_similarity=0.8, is_grounded=False) == 0.0
    assert compute_confidence_score(is_refusal=True) == 0.0

    # Test pure document query with high similarity and full sources
    score_doc = compute_confidence_score(
        avg_similarity=0.80,
        supporting_sources_count=4,
        k_expected=4,
        is_grounded=True,
        has_docs=True,
        has_sql=False,
    )
    assert 0.80 <= score_doc <= 1.0

    # Test pure SQL query with valid flag under configured weights (total = 0.93)
    score_sql = compute_confidence_score(
        supporting_sources_count=2,
        k_expected=4,
        sql_valid=True,
        is_grounded=True,
        has_sql=True,
        has_docs=False,
    )
    assert 0.90 <= score_sql <= 0.95
