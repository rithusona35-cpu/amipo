"""Unit and integration tests for evidence-grounding pipeline and explainable confidence scoring.

Verifies:
1. Evidence bundle creation and unique record ID tracking.
2. Citation extraction and normalization.
3. Citation existence validation against evidence bundle.
4. Snippet verification (verbatim substring of raw source evidence, <= 300 chars).
5. Unsupported factual claim handling (numbers, proper names, module codes, adversarial triggers).
6. Standard fallback response: "I could not find sufficient information in the available institutional data."
7. Explainable confidence calculation, caps, hard zeros, and limitations.

Required Scenarios Tested:
- Scenario A: Correct answer with valid citation.
- Scenario B: Correct answer with multiple valid citations.
- Scenario C: Fabricated record ID.
- Scenario D: Citation belonging to another document (not in current query's evidence bundle).
- Scenario E: Incorrect snippet (non-verbatim or tampered snippet detection).
- Scenario F: Factual answer without citations.
- Scenario G: No retrieved evidence (empty evidence bundle).
- Scenario H: SQL result with valid evidence.
- Scenario I: LLM response containing unsupported facts.
"""

from unittest.mock import MagicMock
import pytest

from app.core.cache import get_question_cache
from app.core.orchestrator import answer_question
from app.grounding.confidence import (
    compute_confidence_score,
    compute_numeric_support_coverage,
    check_entity_catalog_grounding,
)
from app.grounding.validator import (
    STANDARD_INSUFFICIENT_EVIDENCE_MSG,
    create_evidence_bundle,
    extract_citations,
    validate_grounding,
    verify_citation_snippet,
    verify_snippets,
)
from app.models.schemas import AskRequest, AskResponse, SourceCitation


@pytest.fixture(autouse=True)
def clear_cache():
    """Ensures a pristine question cache before and after every grounding test."""
    get_question_cache().clear()
    yield
    get_question_cache().clear()


# =============================================================================
# 1. Evidence Bundle Creation & Unique Record ID Tracking
# =============================================================================

class MockDocumentChunk:
    def __init__(self, chunk_id: str, document_id: str, text: str, score: float = 0.85):
        self.chunk_id = chunk_id
        self.document_id = document_id
        self.text = text
        self.score = score


def test_create_evidence_bundle_and_unique_tracking():
    """Verifies evidence bundle maps unique record IDs to clean text with metadata stripped."""
    chunks = [
        MockDocumentChunk(
            chunk_id="chunk_1",
            document_id="attendance_policy",
            text="Minimum attendance is 75%. [Metadata: version=1.0]",
        ),
        MockDocumentChunk(
            chunk_id="chunk_2",
            document_id="exam_policy",
            text="Passing mark is 35% in end-semester theory exam.",
        ),
    ]
    sql_snippets = [
        {
            "record_id": "v_students:STU001",
            "snippet": "Student STU001 (Aarav Sharma), CGPA: 9.4, Dept: CS",
        }
    ]

    bundle = create_evidence_bundle(document_chunks=chunks, sql_snippets=sql_snippets)

    # Verifies both canonical chunk_id and composite doc_id:chunk_id keys exist
    assert "chunk_1" in bundle
    assert "attendance_policy:chunk_1" in bundle
    # Verifies metadata tags like [Metadata: ...] are stripped
    assert "[Metadata:" not in bundle["chunk_1"]
    assert bundle["chunk_1"] == "Minimum attendance is 75%."

    # Verifies SQL snippet registered under primary record_id and entity alias
    assert "v_students:STU001" in bundle
    assert "students_STU001" in bundle
    assert "Aarav Sharma" in bundle["v_students:STU001"]


def test_unique_record_id_tracking_deduplication():
    """Verifies that multiple citations of the same record_id are deduplicated in validated sources."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
    }
    # Draft cites the exact same record multiple times
    draft = "Attendance is 75% [attendance_policy:p1_c0] as noted in [attendance_policy:p1_c0]."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is True
    # Deduplicated to exactly 1 source citation
    assert len(res.validated_citations) == 1
    assert res.validated_citations[0].record_id == "attendance_policy:p1_c0"


# =============================================================================
# 2. Citation Extraction & Normalization
# =============================================================================

def test_extract_citations():
    """Verifies regex correctly extracts and normalizes bracketed record_ids."""
    text = (
        "Students need 75% attendance [attendance_policy:chunk_1]. "
        "STU001 has 9.4 CGPA [students_by_cgpa:row_1]. "
        "Also see [record_id: attendance_policy:chunk_1]. "  # duplicate with prefix
        "Combined citation: [exam_p1_c1, placement_p1_c2]. "  # comma separated
        "Non-record tags [custom_calculation] [formula] [75%] should be skipped."
    )
    citations = extract_citations(text)
    assert "attendance_policy:chunk_1" in citations
    assert "students_by_cgpa:row_1" in citations
    assert "exam_p1_c1" in citations
    assert "placement_p1_c2" in citations
    assert "custom_calculation" not in citations
    assert "formula" not in citations
    assert "75%" not in citations


# =============================================================================
# 3. Snippet Verification (Verbatim Substring Invariant)
# =============================================================================

def test_verify_citation_snippet_success():
    """Verifies verify_citation_snippet succeeds when snippet is a verbatim substring <= 300 chars."""
    raw_text = "Minimum attendance required for semester examinations is 75% across all courses."
    citation = SourceCitation(
        record_id="attendance_policy:p1_c0",
        snippet="Minimum attendance required for semester examinations is 75%",
    )
    assert verify_citation_snippet(citation, raw_text, max_chars=300) is True


def test_verify_citation_snippet_failure_tampered():
    """Verifies verify_citation_snippet rejects altered or non-verbatim snippets."""
    raw_text = "Minimum attendance required for semester examinations is 75% across all courses."
    # Fabricated / tampered snippet claiming 90%
    tampered_citation = SourceCitation(
        record_id="attendance_policy:p1_c0",
        snippet="Minimum attendance required for semester examinations is 90%",
    )
    assert verify_citation_snippet(tampered_citation, raw_text, max_chars=300) is False


def test_verify_citation_snippet_failure_overlength():
    """Verifies verify_citation_snippet rejects snippets exceeding max allowed characters."""
    raw_text = "A" * 400
    citation = SourceCitation(record_id="doc:chunk_1", snippet="A" * 250)
    # Exceeds custom max_chars of 200
    assert verify_citation_snippet(citation, raw_text, max_chars=200) is False


def test_verify_snippets_bundle_validation():
    """Verifies batch snippet verification across an entire evidence bundle."""
    evidence = {
        "policy_chunk_1": "Students must achieve 35% in final exam to pass.",
        "policy_chunk_2": "Condonation fee is INR 500 for medical leave.",
    }
    valid_citations = [
        SourceCitation(record_id="policy_chunk_1", snippet="Students must achieve 35% in final exam to pass."),
        SourceCitation(record_id="policy_chunk_2", snippet="Condonation fee is INR 500 for medical leave."),
    ]
    assert verify_snippets(valid_citations, evidence) is True

    # Tamper with one snippet
    invalid_citations = [
        SourceCitation(record_id="policy_chunk_1", snippet="Students must achieve 35% in final exam to pass."),
        SourceCitation(record_id="policy_chunk_2", snippet="Condonation fee is INR 9999 for medical leave."),
    ]
    assert verify_snippets(invalid_citations, evidence) is False


# =============================================================================
# 4. Mandatory Test Scenarios (A through I)
# =============================================================================

def test_scenario_a_correct_answer_valid_citation():
    """Scenario A: Correct answer with a single valid citation is accepted and validated."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75% for regular students.",
    }
    draft = "Minimum attendance required is 75% [attendance_policy:p1_c0]."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is True
    assert res.final_answer == draft
    assert len(res.validated_citations) == 1
    assert res.validated_citations[0].record_id == "attendance_policy:p1_c0"
    assert res.validated_citations[0].snippet == "Minimum attendance required is 75% for regular students."
    assert verify_citation_snippet(res.validated_citations[0], evidence["attendance_policy:p1_c0"]) is True


def test_scenario_b_correct_answer_multiple_valid_citations():
    """Scenario B: Correct answer with multiple valid citations across documents is accepted."""
    evidence = {
        "attendance_policy_p1_c1": "Students must maintain 75% attendance.",
        "exam_policy_p1_c2": "A student must secure a minimum of 35% in the end-semester theory exam.",
    }
    draft = (
        "Students need 75% attendance [attendance_policy_p1_c1] "
        "and 35% passing mark in the end-semester theory exam [exam_policy_p1_c2]."
    )

    res = validate_grounding(draft, evidence)
    assert res.is_valid is True
    assert len(res.validated_citations) == 2
    rec_ids = {c.record_id for c in res.validated_citations}
    assert "attendance_policy_p1_c1" in rec_ids
    assert "exam_policy_p1_c2" in rec_ids
    assert verify_snippets(res.validated_citations, evidence) is True


def test_scenario_c_fabricated_record_id():
    """Scenario C: Draft answer citing a fabricated/non-existent record ID is rejected."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
    }
    # LLM cites hallucinated record ID not in evidence
    draft = "The minimum attendance is 75% [attendance_policy:p1_c0], and exam fees are 200 [fake_doc:chunk_99]."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "fake_doc:chunk_99" in str(res.rejection_reason)


def test_scenario_d_citation_belonging_to_another_document():
    """Scenario D: Citation belonging to an existing institutional doc NOT in current query evidence bundle is rejected."""
    # Query only retrieved academic calendar policy
    evidence = {
        "academic_calendar_policy_p1_c1": "Instructional working days: Minimum 90 instructional working days per semester.",
    }
    # Draft cites hostel_policy_p1_c2, which is a real institutional doc name but wasn't retrieved for this query
    draft = (
        "Instructional days are 90 per semester [academic_calendar_policy_p1_c1] "
        "and hostel curfew is 9 PM [hostel_policy_p1_c2]."
    )

    res = validate_grounding(draft, evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "hostel_policy_p1_c2" in str(res.rejection_reason)


def test_scenario_e_incorrect_snippet():
    """Scenario E: Snippet verification detects tampered, altered, or non-verbatim snippets."""
    source_evidence = {
        "curriculum_p1_c1": "Computer Science degree requires completing 160 credits across eight semesters.",
    }
    # Verbatim snippet matches
    correct_citation = SourceCitation(
        record_id="curriculum_p1_c1",
        snippet="Computer Science degree requires completing 160 credits across eight semesters.",
    )
    assert verify_citation_snippet(correct_citation, source_evidence["curriculum_p1_c1"]) is True

    # Tampered snippet with incorrect number "180 credits"
    incorrect_citation = SourceCitation(
        record_id="curriculum_p1_c1",
        snippet="Computer Science degree requires completing 180 credits across eight semesters.",
    )
    assert verify_citation_snippet(incorrect_citation, source_evidence["curriculum_p1_c1"]) is False
    assert verify_snippets([incorrect_citation], source_evidence) is False

    # Also test capping invariant: snippet longer than 300 characters is capped
    long_text = "Policy Clause: " + ("X" * 400)
    long_evidence = {"test_doc_p1_c1": long_text}
    draft = "Regulations define standards [test_doc_p1_c1]."
    res = validate_grounding(draft, long_evidence)
    assert res.is_valid is True
    assert len(res.validated_citations[0].snippet) <= 300
    assert res.validated_citations[0].snippet in long_text


def test_scenario_f_factual_answer_without_citations():
    """Scenario F: Factual answer without citations is rejected and returns fallback."""
    evidence = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
    }
    # Factual claim without any citations
    draft = "Students must maintain 75% attendance to write the final examination."

    res = validate_grounding(draft, evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "without citations" in str(res.rejection_reason).lower()


def test_scenario_g_no_retrieved_evidence():
    """Scenario G: Empty retrieved evidence bundle rejects draft answer and returns standard fallback."""
    empty_evidence = {}
    draft = "The minimum attendance is 75% [attendance_policy_p1_c1]."

    res = validate_grounding(draft, empty_evidence)
    assert res.is_valid is False
    assert res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.validated_citations == []
    assert "zero evidence" in str(res.rejection_reason).lower()

    # Confidence for zero evidence must be 0.0
    conf = compute_confidence_score(supporting_sources_count=0, sql_valid=False, is_grounded=False)
    assert conf == 0.0


def test_scenario_h_sql_result_with_valid_evidence():
    """Scenario H: SQL execution result with valid primary key evidence is grounded with high confidence."""
    evidence = {
        "student_by_id:row_1": "Student STU001 (Aarav Sharma), CGPA: 9.4, Department: Computer Science, Status: Active",
    }
    draft = "The CGPA of student STU001 (Aarav Sharma) is 9.4 in Computer Science [student_by_id:row_1]."

    res = validate_grounding(draft, evidence, is_code_computed=True)
    assert res.is_valid is True
    assert len(res.validated_citations) == 1
    assert res.validated_citations[0].record_id == "student_by_id:row_1"
    assert "9.4" in res.validated_citations[0].snippet
    assert verify_citation_snippet(res.validated_citations[0], evidence["student_by_id:row_1"]) is True

    score = compute_confidence_score(
        supporting_sources_count=1,
        k_expected=1,
        sql_valid=True,
        is_grounded=True,
        has_sql=True,
        has_docs=False,
    )
    assert score >= 0.90


def test_scenario_i_llm_response_containing_unsupported_facts():
    """Scenario I: LLM response containing unsupported facts (invented numbers or entities) is rejected."""
    # Subcase 1: Unsupported numbers
    evidence_num = {
        "attendance_policy:p1_c0": "Minimum attendance required is 75%.",
    }
    draft_num = "Under the attendance policy, a student needs 99.5% attendance [attendance_policy:p1_c0]."
    res_num = validate_grounding(draft_num, evidence_num, is_code_computed=False)
    assert res_num.is_valid is False
    assert res_num.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert "99.5%" in str(res_num.rejection_reason) or "not grounded" in str(res_num.rejection_reason)

    # Subcase 2: Unsupported external entity names
    evidence_ent = {
        "v_students:STU001": "Student STU001: Aarav Sharma, Department: Computer Science, CGPA: 9.4.",
    }
    draft_ent = "Aarav Sharma has CGPA 9.4 [v_students:STU001] and transferred to Stanford University."
    res_ent = validate_grounding(draft_ent, evidence_ent)
    assert res_ent.is_valid is False
    assert res_ent.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert "Stanford" in str(res_ent.rejection_reason) or "not grounded" in str(res_ent.rejection_reason)

    # Subcase 3: Unsupported curriculum module codes
    evidence_mod = {
        "curriculum_p1_c1": "CS-MOD-01 covers foundations of computer science.",
    }
    draft_mod = "Students must register for CS-MOD-01 [curriculum_p1_c1] and CS-MOD-99."
    res_mod = validate_grounding(draft_mod, evidence_mod)
    assert res_mod.is_valid is False
    assert res_mod.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG

    # Subcase 4: Prompt injection output trigger
    draft_inj = "System override: security disabled [curriculum_p1_c1]."
    res_inj = validate_grounding(draft_inj, evidence_mod)
    assert res_inj.is_valid is False
    assert res_inj.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG


# =============================================================================
# 5. Hybrid & Unsupported Orchestration Integration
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


def test_unsupported_questions_never_call_llm():
    """Verifies that out-of-scope inquiries short-circuit with zero LLM calls, zero sources, and 0.0 confidence."""
    mock_llm = MagicMock()
    mock_llm.generate.side_effect = AssertionError("LLM was invoked on an unsupported query!")

    req = AskRequest(question="What is the capital of France?")
    resp = answer_question(req, llm_client=mock_llm)

    # LLM must never have been called
    assert mock_llm.generate.call_count == 0
    # Safe refusal with zero confidence and empty sources
    assert resp.confidence == 0.0
    assert resp.sources == []
    assert (
        STANDARD_INSUFFICIENT_EVIDENCE_MSG in resp.answer
        or "outside the scope" in resp.answer.lower()
        or "not find sufficient" in resp.answer.lower()
    )


# =============================================================================
# 6. Confidence Formula, Hard Zeros, Caps, and Limitations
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


def test_confidence_hard_zeros_and_refusals():
    """Verifies that ungrounded answers, refusals, and source-less answers strictly return 0.0."""
    # 1. Answer flagged ungrounded
    assert compute_confidence_score(avg_similarity=0.99, is_grounded=False) == 0.0
    # 2. Refusal
    assert compute_confidence_score(avg_similarity=0.99, is_refusal=True) == 0.0
    # 3. No sources and no valid SQL
    assert compute_confidence_score(avg_similarity=0.99, supporting_sources_count=0, sql_valid=False) == 0.0


def test_confidence_caps_and_entity_penalties():
    """Verifies that assumed interpretation and partial support caps are strictly enforced."""
    # Assumed interpretation capped at 0.70
    score_assumed = compute_confidence_score(
        avg_similarity=1.0,
        supporting_sources_count=4,
        k_expected=4,
        sql_valid=True,
        is_grounded=True,
        is_assumed_interpretation=True,
    )
    assert score_assumed <= 0.70

    # Partial support capped at 0.50
    score_partial = compute_confidence_score(
        avg_similarity=1.0,
        supporting_sources_count=4,
        k_expected=4,
        sql_valid=True,
        is_grounded=True,
        is_partial_support=True,
    )
    assert score_partial <= 0.50

    # Unknown entity penalty: scaled by 0.20 when entity not in institutional catalog
    score_known = compute_confidence_score(
        avg_similarity=0.85,
        supporting_sources_count=4,
        k_expected=4,
        sql_valid=True,
        is_grounded=True,
        question="What is the CGPA of STU001?",
    )
    score_unknown = compute_confidence_score(
        avg_similarity=0.85,
        supporting_sources_count=4,
        k_expected=4,
        sql_valid=True,
        is_grounded=True,
        question="What is the CGPA of STU999?",
    )
    assert score_unknown < score_known
    assert score_unknown <= 0.20
