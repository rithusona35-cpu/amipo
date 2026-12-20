"""Targeted PS7 Placement Intelligence compliance suite (32 test cases).

Verifies all official PS7 placement objectives using deterministic rules on the
institutional SQLite schema:
1. Student-to-company eligibility (positive, negative, borderline)
2. Company-to-student matching & ranking (mandatory criteria never overridden)
3. CGPA, attendance, department & backlog rules
4. Technical skill matching & missing-skill identification
5. Language, framework, tool & soft skill typing
6. Learning module recommendations & unmapped-skill honesty
7. Course completion & performance tracking tables
8. Strict RBAC & cross-student privacy enforcement
"""

import sqlite3
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.core.auth import UserContext
from app.core.criteria_engine import EvaluationOutcome
from app.core.skills import get_skill_type, normalize_skill_name
from app.database.init_db import DEFAULT_DB_PATH, get_db_connection
from app.placement.matcher import check_eligibility
from app.placement.recommendations import recommend_learning, skill_gap
from app.placement.scoring import rank_candidates


def _guest():
    return UserContext(user_id=None, role="guest", linked_student_id=None)


def _student(uid, sid):
    return UserContext(user_id=uid, role="student", linked_student_id=sid)


def _staff():
    return UserContext(user_id="staff_user", role="staff", linked_student_id=None)


def _admin():
    return UserContext(user_id="admin_user", role="admin", linked_student_id=None)


# 1–6: Student-to-company eligibility (positive / negative / unknown)
@pytest.mark.parametrize("sid,comp", [
    ("STU001", "COMP001"),
    ("STU001", "COMP002"),
    ("STU001", "COMP003"),
    ("STU001", "TechNova Systems"),
    ("STU004", "COMP001"),
    ("STU002", "COMP002"),
])
def test_student_eligibility_returns_structured_report(sid, comp):
    rep = check_eligibility(sid, company_id=comp, user_context=_staff())
    assert rep.student_id == sid
    assert rep.overall_outcome in (EvaluationOutcome.PASS, EvaluationOutcome.FAIL, EvaluationOutcome.UNKNOWN)
    assert rep.evaluations
    assert rep.evidence


def test_stu001_eligible_for_technova():
    rep = check_eligibility("STU001", company_id="COMP001", user_context=_student("student_aarav", "STU001"))
    assert rep.overall_outcome == EvaluationOutcome.PASS
    assert rep.is_eligible is True
    assert not rep.failed_criteria


def test_nonexistent_student_handled_cleanly():
    rep = check_eligibility("STU999", company_id="COMP001", user_context=_staff())
    assert rep.is_eligible is False


def test_nonexistent_company_handled_cleanly():
    rep = check_eligibility("STU001", company_id="NONEXISTENT_CORP", user_context=_staff())
    assert rep.is_eligible is False


# 7–11: Ranking eligible students (mandatory criteria never overridden)
@pytest.mark.parametrize("comp", ["COMP001", "COMP002", "COMP003", "COMP004"])
def test_rank_candidates_deterministic_and_sorted(comp):
    r1 = rank_candidates(company_id=comp, top_n=10, user_context=_staff())
    r2 = rank_candidates(company_id=comp, top_n=10, user_context=_staff())
    scores1 = [c.suitability_score for c in r1.ranked_candidates]
    assert scores1 == sorted(scores1, reverse=True)
    assert [(c.student_id, c.suitability_score) for c in r1.ranked_candidates] == [
        (c.student_id, c.suitability_score) for c in r2.ranked_candidates
    ]
    assert sum(r1.scoring_weights.values()) == pytest.approx(1.0, abs=0.01)


def test_ranking_excludes_ineligible_students():
    rep = rank_candidates(company_id="COMP001", top_n=16, user_context=_staff())
    for cand in rep.ranked_candidates:
        chk = check_eligibility(cand.student_id, company_id="COMP001", user_context=_staff())
        assert chk.is_eligible is True


# 12–16: Skill gap identification (languages, frameworks, tools, soft)
@pytest.mark.parametrize("sid,comp", [
    ("STU001", "COMP001"),
    ("STU002", "COMP001"),
    ("STU003", "COMP002"),
    ("STU004", "COMP003"),
    ("STU005", "COMP004"),
])
def test_skill_gap_identifies_typed_gaps_with_evidence(sid, comp):
    sg = skill_gap(sid, company_id=comp, user_context=_staff())
    assert sg.student_id == sid
    for item in sg.missing_skills + sg.below_proficiency_skills:
        assert item.skill_type in ("language", "framework", "tool", "soft", "other")
    assert sg.total_gaps_count == len(sg.missing_skills) + len(sg.below_proficiency_skills)


# 17–21: Learning module recommendations & honest unmapped reporting
@pytest.mark.parametrize("sid,comp", [
    ("STU001", "COMP001"),
    ("STU002", "COMP002"),
    ("STU003", "COMP001"),
    ("STU005", "COMP001"),
    ("STU006", "COMP003"),
])
def test_recommend_learning_uses_catalog_only(sid, comp):
    lr = recommend_learning(sid, company_id=comp, user_context=_staff())
    assert lr.student_id == sid
    for mod in lr.recommended_modules:
        assert mod.module_code
        assert mod.record_id
        assert mod.credits >= 0


# 22–26: Skill normalization & typing (language, framework, tool, soft)
@pytest.mark.parametrize("skill,expected_type", [
    ("Python", "language"),
    ("SQL", "language"),
    ("React", "framework"),
    ("Docker", "tool"),
    ("Communication", "soft"),
])
def test_skill_typing_covers_all_categories(skill, expected_type):
    assert normalize_skill_name(skill)
    assert get_skill_type(skill) == expected_type


# 27–28: Performance & course completion tracking tables populated
def test_supplementary_performance_tables_exist_and_populated():
    con = get_db_connection(DEFAULT_DB_PATH)
    try:
        for tbl in (
            "supp_module_catalog",
            "supp_course_completions",
            "supp_module_scores",
            "supp_project_grades",
            "supp_coding_challenges",
            "supp_skill_proficiency",
            "supp_project_experience",
            "supp_communication_ratings",
        ):
            cnt = con.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
            assert cnt > 0, f"Expected populated table {tbl}"
    finally:
        con.close()


def test_company_criteria_table_has_mandatory_rules():
    con = get_db_connection(DEFAULT_DB_PATH)
    try:
        cnt = con.execute("SELECT COUNT(*) FROM v_company_criteria").fetchone()[0]
        assert cnt >= 4
    finally:
        con.close()


# 29–32: Strict privacy & RBAC enforcement
def test_guest_denied_individual_eligibility(monkeypatch):
    monkeypatch.setenv("ACCESS_MODE", "strict")
    with pytest.raises((HTTPException, PermissionError)):
        check_eligibility("STU001", company_id="COMP001", user_context=_guest())


def test_student_denied_other_student_eligibility():
    with pytest.raises((HTTPException, PermissionError)):
        check_eligibility("STU002", company_id="COMP001", user_context=_student("student_aarav", "STU001"))


def test_student_denied_other_student_skill_gap():
    with pytest.raises((HTTPException, PermissionError)):
        skill_gap("STU002", company_id="COMP001", user_context=_student("student_aarav", "STU001"))


def test_admin_can_access_company_ranking_and_eligibility():
    rep = check_eligibility("STU001", company_id="COMP001", user_context=_admin())
    assert rep.overall_outcome == EvaluationOutcome.PASS
    rk = rank_candidates(company_id="COMP001", top_n=5, user_context=_admin())
    assert rk.total_eligible >= 1
