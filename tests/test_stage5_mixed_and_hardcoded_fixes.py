"""Regression tests for Stage 5: mixed partial queries, hardcoded fact cleanup, and dynamic entity grounding."""

from app.core.orchestrator import answer_question
from app.grounding.confidence import check_entity_catalog_grounding
from app.models.schemas import AskRequest


def test_cat14_deg_02_mixed_cgpa_and_hostel_room_preserves_cgpa_and_notes_gap():
    """CAT14_DEG_02: Mixed CGPA + unrecorded hostel room keeps STU001 CGPA 9.4 and flags missing room cleanly."""
    resp = answer_question(
        AskRequest(question="What is the CGPA and hostel room number of student STU001?", user_id="admin_user")
    )
    assert "9.4" in resp.answer
    assert "STU001" in resp.answer
    assert "hostel room number" in resp.answer.lower()
    assert "not found" in resp.answer.lower()
    assert resp.confidence <= 0.50
    assert any("STU001" in s.record_id for s in resp.sources)


def test_student_hostel_room_only_does_not_hallucinate_room_or_cgpa():
    """Asking only for an unrecorded student's hostel room number reports gap without inventing room numbers."""
    resp = answer_question(
        AskRequest(question="What is the hostel room number of student STU001?", user_id="admin_user")
    )
    assert "STU001" in resp.answer
    assert "hostel room number" in resp.answer.lower()
    assert "not found" in resp.answer.lower()
    assert resp.confidence <= 0.50


def test_ambiguity_interpretations_match_verified_policy_documents():
    """Short ambiguous terms must never return fabricated 5-day, 9:00 PM girls' curfew, or INR 300 photocopy claims."""
    resp_curfew = answer_question(AskRequest(question="curfew"))
    assert "9:00 PM for girls" not in resp_curfew.answer
    assert "21:30" in resp_curfew.answer

    resp_sched = answer_question(AskRequest(question="schedule"))
    assert "5-day instructional" not in resp_sched.answer
    assert "six-day instructional week" in resp_sched.answer.lower()

    resp_fee = answer_question(AskRequest(question="fees"))
    assert "Photocopy" not in resp_fee.answer
    assert "INR 500" in resp_fee.answer or "500" in resp_fee.answer
    assert "14 calendar days" in resp_fee.answer or "EX-102" in resp_fee.answer

    resp_att = answer_question(AskRequest(question="attendance", user_id="guest_user"))
    assert "70%" in resp_att.answer


def test_confidence_catalog_checks_live_db_and_rejects_fakes():
    """Entity catalog grounding checks live EntityRegistry without hardcoding only 16 senior IDs."""
    assert check_entity_catalog_grounding("What is the CGPA of STU001?") == 1.0
    assert check_entity_catalog_grounding("What is the CGPA of STU999?") == 0.0
    assert check_entity_catalog_grounding("What is the syllabus for CS999?") == 0.0
    assert check_entity_catalog_grounding("Is STU001 eligible for Cyberdyne Systems?") == 0.0
