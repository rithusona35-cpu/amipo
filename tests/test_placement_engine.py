"""Comprehensive test suite for the Placement Engine (STEP PLACEMENT-ENGINE).

Tests cover:
1. check_eligibility with known inputs and outputs (per-criterion PASS/FAIL/UNKNOWN, actual vs required).
2. rank_candidates determinism, scoring bounds [0, 1], component breakdown, tie-breaking.
3. skill_gap classification of missing and below-proficiency skills typed by language/framework/tool/soft.
4. recommend_learning catalog module mapping ordered by gaps closed, with module record_ids, unmapped skills reported without invention.
5. Router classification across intents (ELIGIBILITY_CHECK, RANK_CANDIDATES, SKILL_GAP, LEARNING_PATH) and slot extraction.
6. First-person 'my' and 'am I' resolution via user_id, and clarification with confidence 0.0 when user_id is missing.
7. Grounding validator rejection when an answer names a curriculum module not in the evidence bundle.
8. Deterministic composer end-to-end orchestration without LLM dependency.
"""

from typing import Dict, Any
import pytest

from app.placement.matcher import check_eligibility, EvaluationOutcome
from app.placement.scoring import rank_candidates
from app.placement.recommendations import skill_gap, recommend_learning
from app.core.router import route_query, QueryType
from app.grounding.validator import validate_grounding, STANDARD_INSUFFICIENT_EVIDENCE_MSG
from app.core.orchestrator import _answer_question_pipeline
from app.models.schemas import AskRequest


# =========================================================================
# 1. Eligibility Check (Known Inputs and Outputs)
# =========================================================================
def test_check_eligibility_stu001_passes_technova():
    """STU001 (Aarav Sharma, CS, CGPA 9.4, 0 arrears, 87.5% attendance, 98.0 coding percentile, Python/SQL/Docker)
    must PASS all criteria for TechNova Systems (COMP001).
    """
    report = check_eligibility(student_id="STU001", company_id="COMP001")
    assert report.student_id == "STU001"
    assert report.student_name == "Aarav Sharma"
    assert report.company_id == "COMP001"
    assert report.overall_outcome == EvaluationOutcome.PASS
    assert len(report.criteria_evaluations) >= 5

    # Check individual criteria evaluations
    evals_by_field = {e.field: e for e in report.criteria_evaluations}
    assert "cgpa" in evals_by_field
    assert evals_by_field["cgpa"].outcome == EvaluationOutcome.PASS
    assert evals_by_field["cgpa"].actual_value == 9.4
    assert float(evals_by_field["cgpa"].required_value) <= 9.4

    assert "department" in evals_by_field
    assert evals_by_field["department"].outcome == EvaluationOutcome.PASS
    assert evals_by_field["department"].actual_value == "Computer Science"

    assert "active_arrears" in evals_by_field
    assert evals_by_field["active_arrears"].outcome == EvaluationOutcome.PASS
    assert evals_by_field["active_arrears"].actual_value == 0

    assert "attendance" in evals_by_field
    assert evals_by_field["attendance"].outcome == EvaluationOutcome.PASS

    # Evidence citations must contain record_ids
    assert len(report.evidence) > 0
    rec_ids = {ev["record_id"] for ev in report.evidence}
    assert any("v_students:STU001" in rid for rid in rec_ids)
    assert any("v_company_criteria" in rid for rid in rec_ids)


def test_check_eligibility_stu005_fails_technova_cgpa():
    """STU005 (Ananya Joshi, CGPA 6.9 < 8.5 threshold) must FAIL eligibility for TechNova Systems."""
    report = check_eligibility(student_id="STU005", company_id="COMP001")
    assert report.student_id == "STU005"
    assert report.overall_outcome == EvaluationOutcome.FAIL

    evals_by_field = {e.field: e for e in report.criteria_evaluations}
    assert "cgpa" in evals_by_field
    assert evals_by_field["cgpa"].outcome == EvaluationOutcome.FAIL
    assert evals_by_field["cgpa"].actual_value == 6.9
    assert float(evals_by_field["cgpa"].required_value) == 8.5


def test_check_eligibility_unknown_student():
    """An unknown student ID must return UNKNOWN overall outcome."""
    report = check_eligibility(student_id="STU999", company_id="COMP001")
    assert report.overall_outcome == EvaluationOutcome.UNKNOWN
    assert "not found" in report.summary_reason.lower()


# =========================================================================
# 2. Candidate Ranking (Determinism, Suitability Bounds, Tie-Breakers)
# =========================================================================
def test_rank_candidates_determinism_and_component_breakdown():
    """rank_candidates must be strictly deterministic, scores bounded [0, 1], with 6-component breakdown."""
    run1 = rank_candidates(company_id="COMP001", role_id=None, top_n=5)
    run2 = rank_candidates(company_id="COMP001", role_id=None, top_n=5)

    assert run1.total_eligible_count == run2.total_eligible_count
    assert len(run1.ranked_candidates) == len(run2.ranked_candidates)

    for c1, c2 in zip(run1.ranked_candidates, run2.ranked_candidates):
        assert c1.student_id == c2.student_id
        assert c1.rank == c2.rank
        assert c1.suitability_score == c2.suitability_score
        assert c1.component_scores == c2.component_scores

        # Score bounded [0, 1]
        assert 0.0 <= c1.suitability_score <= 1.0

        # All 6 components present and bounded [0, 1]
        for comp in [
            "skill_coverage",
            "cgpa_margin",
            "coding_performance",
            "project_relevance",
            "attendance",
            "communication",
        ]:
            assert comp in c1.component_scores
            assert 0.0 <= c1.component_scores[comp] <= 1.0

    # First candidate must have highest suitability score (or deterministic tie-break)
    if len(run1.ranked_candidates) >= 2:
        assert run1.ranked_candidates[0].suitability_score >= run1.ranked_candidates[1].suitability_score
        assert run1.ranked_candidates[0].student_id == "STU001"

    # Evidence items must be present
    assert len(run1.evidence) > 0
    assert any("v_students" in ev["record_id"] for ev in run1.evidence)


def test_rank_candidates_top_n_constraint():
    """top_n constraint must cap the number of returned candidates."""
    report = rank_candidates(company_id="COMP001", top_n=1)
    assert len(report.ranked_candidates) <= 1


# =========================================================================
# 3. Skill Gap Analysis (Typed by Language / Framework / Tool / Soft)
# =========================================================================
def test_skill_gap_classification_and_types():
    """skill_gap must return typed missing and below-proficiency skills."""
    gap_rep = skill_gap(student_id="STU005", role_id="Software Development Engineer", company_id="COMP001")
    assert gap_rep.student_id == "STU005"
    assert gap_rep.total_gaps_count > 0

    valid_types = {"language", "framework", "tool", "soft"}
    for gap in gap_rep.missing_skills:
        assert gap.skill_type in valid_types
        assert gap.required_level != ""

    for gap in gap_rep.below_proficiency_skills:
        assert gap.skill_type in valid_types
        assert gap.current_level != ""
        assert gap.required_level != ""

    # Python, SQL, Docker are expected gaps for STU005
    missing_names = {g.skill_name.lower() for g in gap_rep.missing_skills}
    assert "python" in missing_names or "sql" in missing_names or "docker" in missing_names

    # Check evidence record_ids
    assert len(gap_rep.evidence) > 0
    rec_ids = {ev["record_id"] for ev in gap_rep.evidence}
    assert any("v_students:STU005" in rid for rid in rec_ids)


# =========================================================================
# 4. Learning Recommendations (Catalog Modules, Ordered by Gaps Closed, No Invention)
# =========================================================================
def test_recommend_learning_catalog_modules_ordering_and_no_invention():
    """recommend_learning must map gaps to existing catalog modules ordered by gaps closed,
    with unmapped skills explicitly reported and never mapped to invented modules.
    """
    learn_rep = recommend_learning(student_id="STU005", role_id="Software Development Engineer", company_id="COMP001")
    assert learn_rep.student_id == "STU005"

    assert len(learn_rep.recommended_modules) > 0
    # Modules must be sorted in descending order of gaps closed
    gaps_closed_counts = [len(m.gaps_covered) for m in learn_rep.recommended_modules]
    assert gaps_closed_counts == sorted(gaps_closed_counts, reverse=True)

    # Every recommended module must have valid record_id and module code from catalog
    for m in learn_rep.recommended_modules:
        assert m.module_code != ""
        assert m.record_id.startswith("v_module_catalog:") or m.record_id.startswith("supp_curriculum_modules:")
        assert len(m.gaps_covered) > 0

    # Unmapped skills list must contain strings and never assigned a hallucinated module code
    for unmapped in learn_rep.unmapped_skills:
        assert isinstance(unmapped, str)
        assert unmapped != ""


# =========================================================================
# 5. Router Intents & Paraphrases
# =========================================================================
@pytest.mark.parametrize(
    "query,expected_intent",
    [
        ("Check eligibility for student STU001 at TechNova Systems", QueryType.ELIGIBILITY_CHECK),
        ("Is STU005 eligible for TechNova Systems?", QueryType.ELIGIBILITY_CHECK),
        ("Evaluate eligibility of STU001 for Software Development Engineer", QueryType.ELIGIBILITY_CHECK),
        ("Per-criterion eligibility check for STU001 at TechNova", QueryType.ELIGIBILITY_CHECK),
        ("Does STU001 pass criteria for TechNova Systems?", QueryType.ELIGIBILITY_CHECK),
        ("Rank candidates for TechNova Systems", QueryType.RANK_CANDIDATES),
        ("Who are the top 5 candidates for TechNova Systems?", QueryType.RANK_CANDIDATES),
        ("Candidate ranking with suitability score for Software Development Engineer", QueryType.RANK_CANDIDATES),
        ("Rank eligible students for TechNova Systems", QueryType.RANK_CANDIDATES),
        ("Most suitable candidates for TechNova Systems", QueryType.RANK_CANDIDATES),
        ("What are the skill gaps for STU005 for Software Development Engineer?", QueryType.SKILL_GAP),
        ("What skills is student STU005 missing for TechNova Systems?", QueryType.SKILL_GAP),
        ("Skill gap analysis for STU001 at TechNova", QueryType.SKILL_GAP),
        ("Where does STU005 fall short in skills for Software Development Engineer?", QueryType.SKILL_GAP),
        ("Recommend learning path for STU005 for TechNova Systems", QueryType.LEARNING_PATH),
        ("What catalog modules should STU005 study to close skill gaps?", QueryType.LEARNING_PATH),
        ("Recommended courses to bridge skill gaps for STU005", QueryType.LEARNING_PATH),
        ("Study plan to close gaps for Software Development Engineer", QueryType.LEARNING_PATH),
    ],
)
def test_router_placement_intents(query: str, expected_intent: QueryType):
    """Router must accurately map placement queries to their respective intents."""
    decision = route_query(query)
    assert decision.query_type == expected_intent
    assert decision.confidence >= 0.90


# =========================================================================
# 6. Slot Extraction & First-Person Pronouns ('my', 'am I')
# =========================================================================
def test_router_first_person_resolved_via_user_id():
    """'Am I eligible for TechNova Systems?' with user_id='student_aarav' must resolve student_id STU001."""
    decision = route_query("Am I eligible for TechNova Systems?", user_id="student_aarav")
    assert decision.query_type == QueryType.ELIGIBILITY_CHECK
    assert decision.confidence >= 0.90
    assert decision.extracted_slots.get("student_id") == "STU001"
    assert decision.extracted_slots.get("company_name") == "TechNova Systems"


def test_router_first_person_missing_user_clarification():
    """'Am I eligible for TechNova Systems?' without user_id must ask clarifying question with confidence 0.0."""
    decision = route_query("Am I eligible for TechNova Systems?", user_id=None)
    assert decision.confidence == 0.0
    assert decision.method == "rule_needs_user_clarification"
    assert decision.extracted_slots.get("needs_user_clarification") is True


def test_router_slot_extraction_top_n_and_role():
    """Rule-based slot extraction should parse top_n, role, and company."""
    decision = route_query("Rank top 10 candidates for TechNova Systems as Software Development Engineer")
    slots = decision.extracted_slots
    assert slots.get("top_n") == 10
    assert slots.get("company_name") == "TechNova Systems"
    assert slots.get("role") == "Software Development Engineer"


# =========================================================================
# 7. Grounding Validator Rejection on Un-evidenced Module
# =========================================================================
def test_grounding_validator_rejects_un_evidenced_module():
    """An answer naming a curriculum module code (e.g. CS-MOD-99) not present in the evidence must be rejected."""
    evidence = {
        "v_module_catalog:CS-MOD-01": "CS-MOD-01: Full Stack Web Development covers Docker and React.",
        "v_module_catalog:CS-MOD-04": "CS-MOD-04: Database Engineering covers SQL and PostgreSQL.",
    }

    # Draft answer references an invented module CS-MOD-99
    draft_answer = (
        "Based on your profile, you should enroll in CS-MOD-01 [v_module_catalog:CS-MOD-01] "
        "and CS-MOD-99 to cover remaining skill gaps."
    )

    result = validate_grounding(draft_answer, evidence_bundle=evidence)
    assert result.is_valid is False
    assert result.final_answer == STANDARD_INSUFFICIENT_EVIDENCE_MSG
    assert "CS-MOD-99" in str(result.rejection_reason)


def test_grounding_validator_accepts_evidenced_modules():
    """An answer naming only legitimate, evidenced modules must pass validation."""
    evidence = {
        "v_module_catalog:CS-MOD-01": "CS-MOD-01: Full Stack Web Development covers Docker and React.",
        "v_module_catalog:CS-MOD-04": "CS-MOD-04: Database Engineering covers SQL and PostgreSQL.",
    }
    draft_answer = (
        "Recommended modules: CS-MOD-01 [v_module_catalog:CS-MOD-01] and CS-MOD-04 [v_module_catalog:CS-MOD-04]."
    )
    result = validate_grounding(draft_answer, evidence_bundle=evidence)
    assert result.is_valid is True
    assert result.final_answer != STANDARD_INSUFFICIENT_EVIDENCE_MSG


# =========================================================================
# 8. End-to-End Orchestration & Deterministic Composer (No LLM Calls)
# =========================================================================
def test_end_to_end_orchestration_eligibility_check():
    """_answer_question_pipeline produces deterministic composer answer with citations."""
    req = AskRequest(question="Check eligibility of STU001 for TechNova Systems")
    resp = _answer_question_pipeline(req)

    assert resp.confidence >= 0.90
    assert resp.query_type in ("ELIGIBILITY_CHECK", "DATABASE_QUERY")
    assert "ELIGIBLE" in resp.answer or "PASS" in resp.answer
    assert "STU001" in resp.answer
    assert len(resp.sources) > 0
    assert any("v_students:STU001" in s.record_id for s in resp.sources)


def test_end_to_end_orchestration_rank_candidates():
    """_answer_question_pipeline produces deterministic ranking answer with suitability scores."""
    req = AskRequest(question="Rank candidates for TechNova Systems")
    resp = _answer_question_pipeline(req)

    assert resp.confidence >= 0.90
    assert resp.query_type in ("RANK_CANDIDATES", "DATABASE_QUERY")
    assert "Candidate Ranking" in resp.answer or "Suitability Score" in resp.answer
    assert "STU001" in resp.answer
    assert len(resp.sources) > 0


def test_end_to_end_orchestration_first_person_clarification():
    """_answer_question_pipeline returns clarifying question with 0.0 confidence when no user given."""
    req = AskRequest(question="Am I eligible for TechNova Systems?", user_id=None)
    resp = _answer_question_pipeline(req)

    assert resp.confidence == 0.0
    assert "student id" in resp.answer.lower() or "log in" in resp.answer.lower()
    assert resp.sources == []
