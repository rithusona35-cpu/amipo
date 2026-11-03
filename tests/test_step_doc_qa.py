"""Tests for STEP DOC-QA:
1. Policy versions (latest effective version wins, attendance 70% supersedes 75%)
2. No personal record on policy questions
3. Contradiction guard
4. Relevance guard (drops library chunk for internal assessment)
5. Inference guard (removes 'therefore does not operate on weekends')
6. tx-14, tx-15, tx-16 regression cases
"""
import pytest
from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest
from app.grounding.validator import (
    apply_contradiction_guard,
    apply_relevance_guard,
    apply_inference_guard,
    validate_grounding,
)
from app.llm.prompts import STANDARD_INSUFFICIENT_EVIDENCE_MSG


# ===========================================================================
# 1. Regression Tests: tx-14, tx-15, tx-16
# ===========================================================================
def test_tx14_admission_documents_required():
    """tx-14: 'What documents are required for admission?' offers nominal roll statistics."""
    req = AskRequest(question="What documents are required for admission?")
    res = answer_question(req)

    assert "No formal admission requirements" in res.answer or "eligibility criteria document was found" in res.answer
    assert "admitted" in res.answer.lower() or "program" in res.answer.lower()
    assert res.confidence >= 0.70
    assert len(res.sources) > 0


def test_tx15_faculty_strength_unsupported():
    """tx-15: 'What is the faculty strength across departments?' refuses with fixed message and confidence 0.0."""
    req = AskRequest(question="What is the faculty strength across departments?")
    res = answer_question(req)

    assert res.answer.strip() == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.confidence == 0.0
    assert res.query_type == "UNSUPPORTED_QUERY"
    assert len(res.sources) == 0


def test_tx16_faculty_cs_unsupported():
    """tx-16: 'How many faculty are working in Computer Science?' refuses with fixed message and confidence 0.0."""
    req = AskRequest(question="How many faculty are working in Computer Science?")
    res = answer_question(req)

    assert res.answer.strip() == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert res.confidence == 0.0
    assert res.query_type == "UNSUPPORTED_QUERY"
    assert len(res.sources) == 0


# ===========================================================================
# 2. Policy Versions: Latest Effective Version Wins (70% superseding 75%)
# ===========================================================================
def test_two_policy_versions_latest_wins():
    """'What is the attendance requirement?' returns 70% (effective 2026) superseding 75% under POL-ATT-2024.
    Must be identical for STU001 and guest caller, with NO personal record added.
    """
    req_stu = AskRequest(question="What is the attendance requirement?", user_id="STU001")
    res_stu = answer_question(req_stu)

    req_guest = AskRequest(question="What is the attendance requirement?", user_id=None)
    res_guest = answer_question(req_guest)

    # Both answers must be identical
    assert res_stu.answer == res_guest.answer

    # Must state 70% (effective 2026) as current value
    assert "70%" in res_stu.answer
    assert "effective 2026" in res_stu.answer or "2026" in res_stu.answer

    # Must cite latest 2026 chunk
    assert "[attendance_policy_2026_p1_c1]" in res_stu.answer
    cite_ids = [c.record_id for c in res_stu.sources]
    assert "attendance_policy_2026_p1_c1" in cite_ids

    # Must say it supersedes previous 75% standard under POL-ATT-2024
    assert "supersedes" in res_stu.answer.lower()
    assert "75%" in res_stu.answer
    assert "POL-ATT-2024" in res_stu.answer or "2024" in res_stu.answer

    # Must NOT contain personal attendance records or Interpretation 2
    assert "Interpretation 2" not in res_stu.answer
    assert "Personal Attendance Record" not in res_stu.answer
    assert "STU001" not in res_stu.answer


def test_attendance_paraphrases_consistency():
    """Paraphrases of attendance requirements return consistent grounded answers citing latest version."""
    paraphrases = [
        "What is the attendance requirement?",
        "What is the mandatory attendance requirement?",
        "What is the minimum attendance required?",
    ]
    answers = []
    for q in paraphrases:
        res = answer_question(AskRequest(question=q))
        assert "70%" in res.answer
        assert "75%" in res.answer
        assert "[attendance_policy_2026_p1_c1]" in res.answer
        answers.append(res.answer)

    # Identical text across runs/paraphrases
    assert len(set(answers)) == 1


# ===========================================================================
# 3. Contradiction Guard
# ===========================================================================
def test_contradiction_guard_strips_contradictory_hedging():
    """Contradiction guard strips self-negating sentences while preserving grounded statements."""
    evidence = {
        "exam_policy_p1_c1": "Each theory course is evaluated through continuous internal assessment (40%) and end-semester comprehensive examination (60%).",
        "exam_policy_p1_c2": "A student shall be declared to have passed a theory course only if they secure minimum 40% aggregate marks.",
    }

    draft_with_contradiction = (
        "Each theory course is evaluated through continuous internal assessment (40%) and end-semester examination (60%) [exam_policy_p1_c1]. "
        "However, the provided documents do not provide information on the rules for internal assessment."
    )

    cleaned = apply_contradiction_guard(draft_with_contradiction, evidence)
    assert "exam_policy_p1_c1" in cleaned
    assert "do not provide information" not in cleaned


def test_contradiction_guard_blocks_wholly_contradictory_output():
    """When the draft contains only contradictory hedging, it returns empty / triggers refusal."""
    evidence = {
        "exam_policy_p1_c1": "Each theory course is evaluated through continuous internal assessment (40%) and end-semester comprehensive examination (60%).",
    }

    pure_contradiction = "The provided documents do not provide information on internal assessment. No specific details are available."
    cleaned = apply_contradiction_guard(pure_contradiction, evidence)
    assert cleaned == ""

    # When fed through validate_grounding, produces standard refusal
    val_res = validate_grounding(pure_contradiction, evidence)
    assert not val_res.is_valid or val_res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG


# ===========================================================================
# 4. Relevance Guard
# ===========================================================================
def test_relevance_guard_drops_unrelated_library_chunk():
    """Relevance guard drops library lending chunk when answering internal assessment query."""
    evidence = {
        "exam_policy_p1_c1": "Each theory course is evaluated through continuous internal assessment (40%) and end-semester examination (60%).",
        "split_clause_policy_p1_c4": "The maximum overdue fine cap for reserve collection books is strictly capped at INR 500 per book under POL-LIB-2025.",
    }

    draft_with_library = (
        "Each theory course is evaluated through continuous internal assessment (40%) and end-semester examination (60%) [exam_policy_p1_c1]. "
        "Library reserve collection books incur an overdue fine capped at INR 500 [split_clause_policy_p1_c4]."
    )

    cleaned_text, cleaned_bundle = apply_relevance_guard(
        draft_with_library,
        evidence,
        question="What are the rules for internal assessment",
    )

    assert "exam_policy_p1_c1" in cleaned_text
    assert "split_clause_policy_p1_c4" not in cleaned_text
    assert "split_clause_policy_p1_c4" not in cleaned_bundle
    assert "Library reserve collection" not in cleaned_text


# ===========================================================================
# 5. Inference Guard
# ===========================================================================
def test_inference_guard_removes_ungrounded_conclusions():
    """Inference guard removes ungrounded deduction ('therefore the institution does not operate on weekends')."""
    evidence = {
        "academic_calendar_policy_p1_c1": "The institution operates on a standard six-day instructional week from Monday through Saturday.",
    }

    draft_with_inference = (
        "The institution operates on a standard six-day instructional week from Monday through Saturday [academic_calendar_policy_p1_c1]. "
        "Therefore, the institution does not operate on weekends."
    )

    cleaned = apply_inference_guard(draft_with_inference, evidence)

    assert "academic_calendar_policy_p1_c1" in cleaned
    assert "Monday through Saturday" in cleaned
    assert "operate on weekends" not in cleaned
    assert "Therefore" not in cleaned


def test_inference_guard_allows_grounded_inferences():
    """Inference guard retains deduction sentences when days and claims appear in the evidence."""
    evidence = {
        "academic_calendar_policy_p1_c1": "The institution operates on Monday through Friday.",
    }

    grounded_inference = (
        "The institution operates on Monday through Friday [academic_calendar_policy_p1_c1]. "
        "Therefore, classes are held from Monday through Friday."
    )

    cleaned = apply_inference_guard(grounded_inference, evidence)
    assert "Monday through Friday" in cleaned

