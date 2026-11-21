"""
Regression tests for AMIPO HYBRID_QUERY attendance policy consistency,
threshold calculation, admission cohort resolution, and citation agreement.

Verifies:
1. 69% attendance: Condonation conditional on institutional approval under 2026 (INR 2,000) and 2024 (INR 1,500).
2. 70% attendance: Satisfactory without condonation under 2026 (>= 70%); condonation required conditional on approval under 2024 (65-74%).
3. 74% attendance: Satisfactory without condonation under 2026 (>= 70%); condonation required conditional on approval under 2024 (65-74%).
4. 75% attendance: Satisfactory without condonation under both 2026 (>= 70%) and 2024 (>= 75%).
5. STU001 real cohort case: Continuing Semester 6 student governed by baseline 2024 (75% threshold), citing 2026 (70%) only as an explicit comparison.
6. 2026 admitted cohort case: Admitted in July 2026 nominal roll, governed by 2026 amendment.
"""

import pytest
from app.database.query_templates import QueryResult
from app.core.composer import (
    compose_deterministic_answer,
    resolve_attendance_policy,
    get_student_cohort,
)
from app.models.schemas import AskRequest
from app.core.orchestrator import answer_question


def _make_mock_chunk(chunk_id: str, document_id: str, text: str):
    class MockChunk:
        def __init__(self):
            self.chunk_id = chunk_id
            self.document_id = document_id
            self.text = text
            self.source_file = f"{document_id}.txt"
            self.score = 0.95
    return MockChunk()


@pytest.fixture
def chunk_2026():
    return _make_mock_chunk(
        chunk_id="attendance_policy_2026_p1_c1",
        document_id="attendance_policy_2026",
        text="Effective Autumn Semester 2026, the mandatory minimum attendance requirement to appear for End-Semester Final Examinations is revised to 70% in each registered course.",
    )


@pytest.fixture
def chunk_2024():
    return _make_mock_chunk(
        chunk_id="attendance_policy_2024_p1_c1",
        document_id="attendance_policy_2024",
        text="Every enrolled student must maintain a minimum attendance of 75% in each registered course to be eligible to appear for the End-Semester Final Examinations.",
    )


def _build_attendance_qr(student_id: str, student_name: str, attendance_pct: float, course_code: str = "CS301"):
    return QueryResult(
        template_name="student_attendance",
        sql_executed=f"SELECT ... attendance for {student_id}",
        parameters=(student_id,),
        columns=["student_id", "name", "course_code", "course_name", "attended_classes", "total_classes", "attendance_percentage", "condonation_eligible", "detention_risk"],
        rows=[
            {
                "student_id": student_id,
                "name": student_name,
                "course_code": course_code,
                "course_name": "Sample Course",
                "attended_classes": int(attendance_pct * 0.4),
                "total_classes": 40,
                "attendance_percentage": attendance_pct,
                "condonation_eligible": "No",
                "detention_risk": "No",
            }
        ],
        row_count=1,
    )


# =============================================================================
# 1. Regression Tests: 69% Attendance (Conditional on Approval)
# =============================================================================

def test_attendance_69_percent_under_2026_policy(chunk_2026):
    """69% under 2026 policy: Condonation eligible (60-69%), fee INR 2,000, conditional on institutional approval."""
    qr = _build_attendance_qr("STU_2026_0001", "Kavya Nair", 69.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is student eligible to appear for exams under the 2026 attendance policy?",
        document_chunks=[chunk_2026],
    )

    assert "condonation" in ans.lower()
    assert "conditional on" in ans.lower() or "approval" in ans.lower()
    assert "INR 2,000" in ans or "2,000" in ans
    assert "[attendance_policy_2026_p1_c2]" in ans
    assert any(c.record_id == "attendance_policy_2026_p1_c2" for c in cites)
    assert not any(c.record_id == "attendance_policy_2026_p1_c1" for c in cites)  # not directly satisfactory


def test_attendance_69_percent_under_2024_policy(chunk_2024):
    """69% under 2024 policy: Condonation eligible (65-74%), fee INR 1,500, conditional on institutional approval."""
    qr = _build_attendance_qr("STU001", "Aarav Sharma", 69.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU001 eligible to appear for exams under the 2024 baseline attendance policy?",
        document_chunks=[chunk_2024],
    )

    assert "condonation" in ans.lower()
    assert "conditional on" in ans.lower() or "approval" in ans.lower()
    assert "INR 1,500" in ans or "1,500" in ans
    assert "[attendance_policy_2024_p1_c2]" in ans
    assert any(c.record_id == "attendance_policy_2024_p1_c2" for c in cites)


# =============================================================================
# 2. Regression Tests: 70% Attendance
# =============================================================================

def test_attendance_70_percent_under_2026_policy(chunk_2026):
    """70% under 2026 policy: Satisfactory (>= 70%), eligible without condonation, citing attendance_policy_2026_p1_c1."""
    qr = _build_attendance_qr("STU_2026_0001", "Kavya Nair", 70.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is student eligible to appear for exams under the 2026 attendance policy?",
        document_chunks=[chunk_2026],
    )

    assert "satisfactory" in ans.lower()
    assert "70%" in ans
    assert "without condonation" in ans.lower()
    assert "[attendance_policy_2026_p1_c1]" in ans
    assert any(c.record_id == "attendance_policy_2026_p1_c1" for c in cites)


def test_attendance_70_percent_under_2024_policy(chunk_2024):
    """70% under 2024 policy (senior cohort): Condonation required conditional on approval, citing attendance_policy_2024_p1_c2."""
    qr = _build_attendance_qr("STU001", "Aarav Sharma", 70.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU001 eligible to appear for exams under the 2024 baseline attendance policy?",
        document_chunks=[chunk_2024],
    )

    assert "condonation" in ans.lower()
    assert "conditional on" in ans.lower() or "approval" in ans.lower()
    assert "INR 1,500" in ans or "1,500" in ans
    assert "[attendance_policy_2024_p1_c2]" in ans
    assert any(c.record_id == "attendance_policy_2024_p1_c2" for c in cites)


# =============================================================================
# 3. Regression Tests: 74% Attendance
# =============================================================================

def test_attendance_74_percent_under_2026_policy(chunk_2026):
    """74% under 2026 policy: Satisfactory (>= 70%), eligible without condonation, citing attendance_policy_2026_p1_c1."""
    qr = _build_attendance_qr("STU_2026_0001", "Kavya Nair", 74.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is student eligible to appear for exams under the 2026 attendance policy?",
        document_chunks=[chunk_2026],
    )

    assert "satisfactory" in ans.lower()
    assert "70%" in ans
    assert "without condonation" in ans.lower()
    assert "[attendance_policy_2026_p1_c1]" in ans
    assert any(c.record_id == "attendance_policy_2026_p1_c1" for c in cites)


def test_attendance_74_percent_under_2024_policy(chunk_2024):
    """74% under 2024 policy (senior cohort): Condonation required conditional on approval, citing attendance_policy_2024_p1_c2."""
    qr = _build_attendance_qr("STU001", "Aarav Sharma", 74.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU001 eligible to appear for exams under the 2024 baseline attendance policy?",
        document_chunks=[chunk_2024],
    )

    assert "condonation" in ans.lower()
    assert "conditional on" in ans.lower() or "approval" in ans.lower()
    assert "INR 1,500" in ans or "1,500" in ans
    assert "[attendance_policy_2024_p1_c2]" in ans
    assert any(c.record_id == "attendance_policy_2024_p1_c2" for c in cites)


# =============================================================================
# 4. Regression Tests: 75% Attendance
# =============================================================================

def test_attendance_75_percent_under_2026_policy(chunk_2026):
    """75% under 2026 policy: Satisfactory (>= 70%), eligible without condonation, citing attendance_policy_2026_p1_c1."""
    qr = _build_attendance_qr("STU_2026_0001", "Kavya Nair", 75.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is student eligible to appear for exams under the 2026 attendance policy?",
        document_chunks=[chunk_2026],
    )

    assert "satisfactory" in ans.lower()
    assert "70%" in ans
    assert "without condonation" in ans.lower()
    assert "[attendance_policy_2026_p1_c1]" in ans
    assert any(c.record_id == "attendance_policy_2026_p1_c1" for c in cites)


def test_attendance_75_percent_under_2024_policy(chunk_2024):
    """75% under 2024 policy: Satisfactory (>= 75%), eligible without condonation, citing attendance_policy_2024_p1_c1."""
    qr = _build_attendance_qr("STU001", "Aarav Sharma", 75.0)
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU001 eligible to appear for exams under the 2024 baseline attendance policy?",
        document_chunks=[chunk_2024],
    )

    assert "satisfactory" in ans.lower()
    assert "75%" in ans
    assert "without condonation" in ans.lower()
    assert "[attendance_policy_2024_p1_c1]" in ans
    assert any(c.record_id == "attendance_policy_2024_p1_c1" for c in cites)


# =============================================================================
# 5. End-to-End Orchestrator Regression Test: STU001 Consistency
# =============================================================================

def test_stu001_end_to_end_hybrid_attendance_consistency():
    """STU001 real data test:
    - CS301 = 95%, CS302 = 90%
    - Primary governing requirement: 75% under POL-ATT-2024 [attendance_policy_2024_p1_c1]
    - Verified cohort: Continuing Semester 6 student in institutional students registry
    - Eligible without condonation under governing 2024 standard
    - 2026 policy 70% threshold mentioned ONLY as an explicit comparison
    - NO internal contradiction between 75% claim and 2026 citation.
    """
    req = AskRequest(
        question="Is STU001 eligible to appear for the semester examinations based on the 2026 attendance policy?",
        user_id="STU001",
    )
    res = answer_question(req)

    assert res.query_type == "HYBRID_QUERY"
    ans = res.answer

    # 1. Governing requirement for senior student STU001 must be 75% under POL-ATT-2024
    assert "75%" in ans
    assert "POL-ATT-2024" in ans
    assert "[attendance_policy_2024_p1_c1]" in ans
    assert any(s.record_id == "attendance_policy_2024_p1_c1" for s in res.sources)

    # 2. Must state eligibility without condonation under governing regulation
    assert "satisfactory" in ans.lower()
    assert "without condonation" in ans.lower()

    # 3. Verified cohort reasoning: Continuing Semester 6 student registered in students registry
    assert "Semester 6" in ans
    assert "students registry" in ans.lower() or "continuing" in ans.lower()

    # 4. 2026 policy 70% threshold is mentioned ONLY as an explicit comparison
    assert "For comparison" in ans
    assert "70%" in ans
    assert "[attendance_policy_2026_p1_c1]" in ans
    assert any(s.record_id == "attendance_policy_2026_p1_c1" for s in res.sources)

    # 5. Database course citations present
    assert "[attendance:STU001:CS301]" in ans or any(s.record_id == "attendance:STU001:CS301" for s in res.sources)
    assert "[attendance:STU001:CS302]" in ans or any(s.record_id == "attendance:STU001:CS302" for s in res.sources)


# =============================================================================
# 6. Admission Cohort Resolution Test: Pre-2026 vs 2026 Intake
# =============================================================================

def test_student_cohort_resolution():
    """Checks that get_student_cohort correctly distinguishes continuing students from 2026 admissions."""
    # STU001: continuing Semester 6 student in `students` table (unrecorded admission date)
    c1 = get_student_cohort("STU001")
    assert c1["is_2026_cohort"] is False
    assert c1["has_authoritative_cohort"] is False
    assert c1["date_of_admn"] is None
    assert c1["table"] == "students"
    assert c1["semester"] == 6
    assert "continuing Semester 6" in c1["cohort_desc"]

    # 2026 intake student in `admitted_students` table (authoritative admission date)
    c2 = get_student_cohort("STU_2026_0001")
    assert c2["is_2026_cohort"] is True
    assert c2["has_authoritative_cohort"] is True
    assert "2026" in c2["date_of_admn"]
    assert "July 2026 nominal roll" in c2["cohort_desc"]


# =============================================================================
# 7. Live Streamlit Exact Questions Regression Suite
# =============================================================================

def test_stu001_exact_failing_question_live_regression():
    """Exact live Streamlit failing question regression:
    'Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?'
    Verifies:
    1. Routed to HYBRID_QUERY with high confidence.
    2. Takes fast deterministic attendance path (no mid-sentence truncation).
    3. Cites recorded course attendance: CS301 (95%) and CS302 (90%).
    4. States explicit limitation: admission date is unrecorded, so authoritative records do not establish cohort governance.
    5. Cites baseline POL-ATT-2024 (75% threshold) with [attendance_policy_2024_p1_c1].
    6. Cites revised 2026 regulations (70% threshold) with [attendance_policy_2026_p1_c1] as explicit comparison.
    7. Concludes eligible to appear for examinations without condonation under both candidate regulations.
    8. Never conflates CGPA 9.4 with attendance criteria.
    9. Answer is not truncated and ends with proper terminal punctuation.
    """
    req = AskRequest(
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
    )
    res = answer_question(req)

    assert res.query_type == "HYBRID_QUERY"
    assert res.confidence >= 0.90
    ans = res.answer

    # Must cite per-course attendance records
    assert "CS301 (95" in ans or "CS301 (95.0%)" in ans
    assert "CS302 (90" in ans or "CS302 (90.0%)" in ans
    assert any("CS301" in s.record_id for s in res.sources)
    assert any("CS302" in s.record_id for s in res.sources)

    # Must state explicit limitation on cohort governance
    assert "Limitation on cohort governance" in ans

    # Must cite baseline requirement (75%)
    assert "75%" in ans
    assert "POL-ATT-2024" in ans
    assert "[attendance_policy_2024_p1_c1]" in ans
    assert any(s.record_id == "attendance_policy_2024_p1_c1" for s in res.sources)

    # Must cite 2026 policy as explicit comparison (70%)
    assert "For comparison" in ans
    assert "70%" in ans
    assert "[attendance_policy_2026_p1_c1]" in ans
    assert any(s.record_id == "attendance_policy_2026_p1_c1" for s in res.sources)

    # Must state eligibility without condonation
    assert "without condonation" in ans.lower()
    assert "eligible to appear for examinations" in ans.lower()

    # Never claim CGPA satisfies attendance
    assert "cgpa 9.4 satisfies" not in ans.lower()
    assert "cgpa" not in ans.lower() or "students registry" in ans.lower()

    # Truncation check
    assert ans.endswith((".", "]", "!"))
    assert not ans.endswith((",", ";", ":", "-", "—"))
    assert ans.count("[") == ans.count("]")


def test_stu001_exact_passing_question_live_regression():
    """Exact live Streamlit passing question regression:
    'Is STU001 eligible under the 2026 attendance policy?'
    Verifies:
    1. Starts with a direct answer: Yes, 90% minimum attendance meets the hypothetical 70% threshold.
    2. Separately explains whether the 2026 policy actually governs STU001.
    3. Cites recorded course attendance CS301 (95%) and CS302 (90%).
    4. Cites both policies accurately.
    """
    req = AskRequest(
        question="Is STU001 eligible under the 2026 attendance policy?",
    )
    res = answer_question(req)

    assert res.query_type == "HYBRID_QUERY"
    ans = res.answer

    # Must lead directly with Yes
    assert ans.startswith("Yes")
    assert "CS301" in ans
    assert "CS302" in ans
    assert "70%" in ans
    assert "[attendance_policy_2026_p1_c1]" in ans

    # Separately explains governing policy
    assert "Separately, regarding whether the 2026 policy governs this student" in ans
    assert "75%" in ans
    assert "POL-ATT-2024" in ans
    assert "[attendance_policy_2024_p1_c1]" in ans
    assert "without condonation" in ans.lower()


# =============================================================================
# 8. Examination Eligibility Paraphrase Regression Tests
# =============================================================================

@pytest.mark.parametrize(
    "question",
    [
        "What is STU001's exam eligibility under the attendance policy?",
        "Is STU001 allowed to sit exams under institutional policy?",
        "Can STU001 appear for end-semester exams?",
        "Is STU001 eligible to write end-semester examinations?",
    ],
)
def test_student_exam_eligibility_paraphrases(question):
    """Verifies all recognized examination eligibility paraphrases use verified attendance-policy calculation."""
    req = AskRequest(question=question)
    res = answer_question(req)

    assert res.query_type in ("HYBRID_QUERY", "DATABASE_QUERY")
    ans = res.answer

    # Must cite course attendance
    assert "CS301" in ans
    assert "CS302" in ans
    # Must cite governing requirement
    assert "75%" in ans
    assert "without condonation" in ans.lower()
    assert "[attendance_policy_2024_p1_c1]" in ans
    # No CGPA conflation
    assert "satisfies" not in ans.lower() or "attendance" in ans.lower()


# =============================================================================
# 9. Missing Attendance Records Limitation Test
# =============================================================================

def test_missing_attendance_records_limitation():
    """When a student has no attendance records, returns a supported limitation/refusal citing the gap."""
    qr = QueryResult(
        template_name="student_attendance",
        sql_executed="SELECT ...",
        parameters=("STU_NO_ATT",),
        columns=["student_id", "course_code"],
        rows=[],
        row_count=0,
        metadata={"student_id": "STU_NO_ATT"},
    )
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU_NO_ATT eligible to appear for end-semester examinations under the policy applicable to their cohort?",
    )

    assert "No course attendance records found" in ans
    assert "STU_NO_ATT" in ans
    assert "cannot be established without verified course attendance data" in ans
    assert "[attendance:STU_NO_ATT]" in ans
    assert any(c.record_id == "attendance:STU_NO_ATT" for c in cites)


# =============================================================================
# 10. Unauthorized Student Access Control Regression Test
# =============================================================================

def test_unauthorized_student_access_rejected():
    """Student STU002 attempting to query STU001's examination attendance eligibility is blocked."""
    from app.database.query_templates import UserContext
    from app.core.cache import get_question_cache

    get_question_cache().clear()
    ctx = UserContext(user_id="student_user", role="student", linked_student_id="STU002")
    req = AskRequest(
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
        user_id="student_user",
    )
    res = answer_question(req, user_context=ctx)

    assert "Access Denied" in res.answer
    assert "STU001" in res.answer
    # No course data leaked
    assert "CS301" not in res.answer
    assert "CS302" not in res.answer


# =============================================================================
# 11. Grounding Validator Conflation & Truncation Defense Tests
# =============================================================================

def test_grounding_validator_rejects_cgpa_attendance_conflation():
    """Grounding validator rejects answers claiming CGPA satisfies attendance requirements."""
    from app.grounding.validator import validate_grounding, STANDARD_INSUFFICIENT_EVIDENCE_MSG

    evidence = {
        "students:STU001": "student_id=STU001; name=Aarav Sharma; cgpa=9.4",
        "attendance_policy_2024_p1_c1": "Every enrolled student must maintain a minimum attendance of 75%.",
    }
    conflated_draft = (
        "STU001 has a CGPA of 9.4 which satisfies the 75% attendance requirement under governing regulations [attendance_policy_2024_p1_c1]."
    )

    result = validate_grounding(conflated_draft, evidence)
    assert result.is_valid is False
    assert result.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert "conflation" in (result.rejection_reason or "").lower()


def test_grounding_validator_rejects_truncated_output():
    """Grounding validator rejects outputs truncated mid-sentence or mid-token."""
    from app.grounding.validator import validate_grounding, STANDARD_INSUFFICIENT_EVIDENCE_MSG

    evidence = {
        "attendance_policy_2024_p1_c1": "Every enrolled student must maintain a minimum attendance of 75%.",
    }

    # Case 1: Dangling tail word
    dangling_draft = (
        "STU001 is eligible to appear for end-semester examinations under the policy applicable to their"
    )
    res1 = validate_grounding(dangling_draft, evidence)
    assert res1.is_valid is False
    assert res1.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert "truncated" in (res1.rejection_reason or "").lower()

    # Case 2: Unbalanced brackets (mid-token cut)
    unbalanced_draft = (
        "STU001 meets attendance requirement [attendance_policy_2024_p1_c1"
    )
    res2 = validate_grounding(unbalanced_draft, evidence)
    assert res2.is_valid is False
    assert res2.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG

    # Case 3: Dangling comma
    comma_draft = (
        "STU001 meets the mandatory 75% attendance requirement under regulations,"
    )
    res3 = validate_grounding(comma_draft, evidence)
    assert res3.is_valid is False
    assert res3.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG


# =============================================================================
# 12. Bug Verification Cases A Through E
# =============================================================================

def test_case_a_failing_question_cohort_policy_attendance_not_cgpa():
    """Case A: When asked 'Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?'
    - Routes to HYBRID_QUERY.
    - Evaluates verified per-course attendance (CS301=95%, CS302=90%), NOT CGPA.
    - Identifies governing baseline policy POL-ATT-2024 (75% threshold) [attendance_policy_2024_p1_c1].
    - Mentions 2026 policy (70%) only as an explicit comparison.
    - Never equates CGPA 9.4 with attendance.
    - Concludes eligible to appear for examinations without condonation.
    - No mid-sentence truncation.
    """
    req = AskRequest(
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
    )
    res = answer_question(req)

    assert res.query_type == "HYBRID_QUERY"
    ans = res.answer

    # Must cite verified course attendance
    assert "CS301" in ans and "95" in ans
    assert "CS302" in ans and "90" in ans

    # Must state explicit limitation on cohort governance
    assert "Limitation on cohort governance" in ans

    # Must cite governing 2024 policy (75%)
    assert "75%" in ans
    assert "POL-ATT-2024" in ans
    assert "[attendance_policy_2024_p1_c1]" in ans

    # Must cite 2026 policy only as comparison (70%)
    assert "70%" in ans
    assert "POL-ATT-2026-REV" in ans
    assert "[attendance_policy_2026_p1_c1]" in ans

    # Eligible without condonation
    assert "without condonation" in ans.lower()
    assert "eligible to appear for examinations" in ans.lower()

    # Never claim CGPA satisfies attendance
    assert "cgpa 9.4 satisfies" not in ans.lower()
    assert "cgpa" not in ans.lower() or "students registry" in ans.lower()

    # No mid-sentence truncation
    assert ans.endswith((".", "]", "!"))
    assert not ans.endswith((",", ";", ":", "-", "—"))
    assert ans.count("[") == ans.count("]")


def test_case_b_passing_question_explicit_2026_policy():
    """Case B: When asked 'Is STU001 eligible under the 2026 attendance policy?'
    - Routes to HYBRID_QUERY.
    - Starts with a direct answer: Yes, 90% minimum attendance meets the hypothetical 70% threshold.
    - Separately explains whether the 2026 policy actually governs STU001.
    - Cites both policies accurately.
    """
    req = AskRequest(
        question="Is STU001 eligible under the 2026 attendance policy?",
    )
    res = answer_question(req)

    assert res.query_type == "HYBRID_QUERY"
    ans = res.answer

    # Starts with a direct Yes
    assert ans.startswith("Yes")

    # Must cite course attendance
    assert "CS301" in ans and "CS302" in ans

    # 2026 revised policy (70%) direct answer
    assert "70%" in ans
    assert "POL-ATT-2026-REV" in ans
    assert "[attendance_policy_2026_p1_c1]" in ans

    # Separately explains whether 2026 policy governs student
    assert "Separately, regarding whether the 2026 policy governs this student" in ans
    assert "baseline 2024 attendance regulations (POL-ATT-2024)" in ans
    assert "[attendance_policy_2024_p1_c1]" in ans
    assert "75%" in ans

    # Satisfies without condonation
    assert "without condonation" in ans.lower()


def test_case_c_missing_attendance_records_returns_limitation():
    """Case C: When attendance records are missing for a student:
    - Answer explicitly states that attendance eligibility cannot be determined from available data.
    - Never infers or substitutes attendance from CGPA, semester, or other student attributes.
    - Cites the attendance limitation record.
    """
    qr = QueryResult(
        template_name="student_attendance",
        sql_executed="SELECT ... FROM attendance WHERE student_id = 'STU_NO_ATT'",
        parameters=("STU_NO_ATT",),
        columns=["student_id", "course_code"],
        rows=[],
        row_count=0,
        metadata={"student_id": "STU_NO_ATT"},
    )
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU_NO_ATT eligible to appear for end-semester examinations under the policy applicable to their cohort?",
    )

    assert "No course attendance records found" in ans
    assert "cannot be established without verified course attendance data" in ans
    assert "[attendance:STU_NO_ATT]" in ans
    assert any(c.record_id == "attendance:STU_NO_ATT" for c in cites)
    # CGPA is never mentioned or used as attendance substitute
    assert "cgpa" not in ans.lower()


def test_case_d_cgpa_marks_semester_never_used_as_attendance(chunk_2024):
    """Case D: High CGPA student with low attendance (62%) is detained or requires condonation:
    - CGPA 9.4 does NOT override or satisfy the attendance requirement.
    - Eligibility strictly reflects attendance percentages against attendance policy thresholds.
    """
    # 62% attendance under 2024 policy (<65% threshold => detained)
    qr = QueryResult(
        template_name="student_attendance",
        sql_executed="SELECT ...",
        parameters=("STU001",),
        columns=["student_id", "name", "course_code", "course_name", "attended_classes", "total_classes", "attendance_percentage", "condonation_eligible", "detention_risk"],
        rows=[
            {
                "student_id": "STU001",
                "name": "Aarav Sharma",
                "course_code": "CS301",
                "course_name": "Operating Systems",
                "attended_classes": 25,
                "total_classes": 40,
                "attendance_percentage": 62.5,
                "condonation_eligible": "No",
                "detention_risk": "Yes",
            }
        ],
        row_count=1,
    )
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
        document_chunks=[chunk_2024],
    )

    # 62.5% is below 65% in 2024 baseline policy => detained
    assert "detained" in ans.lower()
    assert "not eligible for examinations" in ans.lower()
    assert "[attendance_policy_2024_p1_c4]" in ans
    # High CGPA is never used to grant eligibility
    assert "cgpa" not in ans.lower() or "students registry" in ans.lower()
    assert "satisfies" not in ans.lower()


def test_case_e_citation_validation_and_grounding():
    """Case E: Citation validation:
    - Attendance claims cite per-course attendance records.
    - Policy claims cite governing document chunks ([attendance_policy_2024_p1_c1], [attendance_policy_2026_p1_c1]).
    - Brackets are balanced and terminal punctuation is valid.
    """
    req = AskRequest(
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
    )
    res = answer_question(req)

    ans = res.answer
    # Balanced brackets
    assert ans.count("[") == ans.count("]"), f"Unbalanced brackets in answer: {ans}"
    assert ans.count("[") >= 3  # at least course citations + 2024 policy + 2026 policy

    # Specific citations present
    assert "[attendance_policy_2024_p1_c1]" in ans
    assert "[attendance_policy_2026_p1_c1]" in ans
    assert "[attendance:STU001:CS301]" in ans or "[student_attendance:1]" in ans
    assert "[attendance:STU001:CS302]" in ans or "[student_attendance:2]" in ans

    # Valid terminal punctuation
    assert ans.endswith((".", "!", "]")), f"Invalid terminal punctuation: {ans[-1]}"
    assert not ans.endswith((",", ";", ":", "-", "—"))


# =============================================================================
# 13. Strengthened Citation and Grounding Regression Suite (Requirement 4)
# =============================================================================

def test_attendance_citations_resolve_to_correct_student_and_course():
    """Verify each attendance citation resolves to the correct student and course."""
    req = AskRequest(
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
    )
    res = answer_question(req)

    att_sources = [s for s in res.sources if "attendance:" in s.record_id]
    assert len(att_sources) >= 2, f"Expected at least 2 course attendance citations, got: {att_sources}"

    found_courses = set()
    for s in att_sources:
        parts = s.record_id.split(":")
        assert len(parts) == 3, f"Unexpected citation format: {s.record_id}"
        assert parts[0] == "attendance"
        assert parts[1] == "STU001", f"Citation student ID mismatch: {parts[1]} != STU001"
        assert parts[2] in ("CS301", "CS302"), f"Unexpected course code: {parts[2]}"
        found_courses.add(parts[2])

        # Verify snippet content
        assert "STU001" in s.snippet or "Aarav" in s.snippet
        assert parts[2] in s.snippet

    assert found_courses == {"CS301", "CS302"}, f"Missing expected courses: {found_courses}"


def test_policy_citations_support_stated_percentages():
    """Verify each policy citation supports the stated percentage."""
    req = AskRequest(
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
    )
    res = answer_question(req)

    # 1. Check 2024 policy citation supports 75%
    c_2024 = next((s for s in res.sources if s.record_id == "attendance_policy_2024_p1_c1"), None)
    assert c_2024 is not None, "Missing citation for attendance_policy_2024_p1_c1"
    assert "75%" in c_2024.snippet, f"2024 citation snippet does not support 75%: {c_2024.snippet}"

    # 2. Check 2026 policy citation supports 70%
    c_2026 = next((s for s in res.sources if s.record_id == "attendance_policy_2026_p1_c1"), None)
    assert c_2026 is not None, "Missing citation for attendance_policy_2026_p1_c1"
    assert "70%" in c_2026.snippet, f"2026 citation snippet does not support 70%: {c_2026.snippet}"

    # 3. Check answer pairs thresholds with proper documents
    ans = res.answer
    assert "75%" in ans and "POL-ATT-2024" in ans
    assert "70%" in ans and "POL-ATT-2026-REV" in ans


def test_reject_mismatched_and_fabricated_citations():
    """Grounding validator rejects answers citing nonexistent or mismatched evidence."""
    from app.grounding.validator import validate_grounding, STANDARD_INSUFFICIENT_EVIDENCE_MSG

    evidence = {
        "attendance_policy_2026_p1_c1": "Effective Autumn Semester 2026, minimum attendance is 70% in each registered course.",
        "attendance:STU001:CS301": "student_id=STU001; course=CS301; attendance_percentage=95.0%",
    }

    # Case 1: Fabricated citation ID
    draft_fake_id = "STU001 meets attendance under policy [fake_attendance_policy_chunk]."
    res1 = validate_grounding(draft_fake_id, evidence)
    assert res1.is_valid is False
    assert res1.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG

    # Case 2: Mismatched percentage claim (claiming 75% while citing 70% policy)
    draft_mismatch = "STU001 meets 75% attendance requirement under regulations [attendance_policy_2026_p1_c1]."
    res2 = validate_grounding(draft_mismatch, evidence)
    assert res2.is_valid is False
    assert res2.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG

    # Case 3: Citing wrong student record
    draft_wrong_student = "STU001 has 95% attendance [attendance:STU002:CS301]."
    res3 = validate_grounding(draft_wrong_student, evidence)
    assert res3.is_valid is False
    assert res3.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG


def test_cgpa_cannot_satisfy_attendance_requirement_comprehensive(chunk_2024):
    """Verify CGPA cannot satisfy an attendance requirement across validator and composer."""
    from app.grounding.validator import validate_grounding, STANDARD_INSUFFICIENT_EVIDENCE_MSG

    evidence = {
        "students:STU001": "student_id=STU001; name=Aarav Sharma; cgpa=9.4",
        "attendance_policy_2024_p1_c1": "Every enrolled student must maintain a minimum attendance of 75%.",
    }

    # 1. Validator rejects CGPA-attendance conflation claim
    conflated_draft = "STU001 has a CGPA of 9.4 which satisfies the 75% attendance requirement [attendance_policy_2024_p1_c1]."
    val_res = validate_grounding(conflated_draft, evidence)
    assert val_res.is_valid is False
    assert val_res.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG

    # 2. Composer with high CGPA (9.4) but low attendance (62%) strictly produces detention
    qr = QueryResult(
        template_name="student_attendance",
        sql_executed="SELECT ...",
        parameters=("STU001",),
        columns=["student_id", "name", "course_code", "course_name", "attended_classes", "total_classes", "attendance_percentage", "condonation_eligible", "detention_risk"],
        rows=[
            {
                "student_id": "STU001",
                "name": "Aarav Sharma",
                "course_code": "CS301",
                "course_name": "Operating Systems",
                "attended_classes": 25,
                "total_classes": 40,
                "attendance_percentage": 62.5,
                "condonation_eligible": "No",
                "detention_risk": "Yes",
            }
        ],
        row_count=1,
    )
    ans, cites = compose_deterministic_answer(
        qr,
        question="Is STU001 eligible to appear for end-semester examinations under the policy applicable to their cohort?",
        document_chunks=[chunk_2024],
    )
    assert "detained" in ans.lower()
    assert "not eligible for examinations" in ans.lower()
    assert "satisfies" not in ans.lower()
