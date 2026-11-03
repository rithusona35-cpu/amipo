"""Unit and property-based tests for the data-driven criteria engine and STEP F2 semantics."""

import random
import pytest
import pandas as pd
from typing import Dict, Any, List

from app.core.criteria_engine import (
    CriteriaEngine,
    CriteriaRule,
    EvaluationOutcome,
    ProficiencyScale,
    normalize_numeric,
    CANONICAL_FIELDS,
)
from app.database.init_db import get_db_connection
from app.database.query_templates import (
    query_company_eligibility_check,
    query_students_eligible_for_company,
    query_student_attendance,
    query_student_skill_gap,
    query_student_grades,
    query_students_by_cgpa_threshold,
)
from app.core.composer import compose_deterministic_answer


# =============================================================================
# 1. Unit Tests for STEP F2 Requirements (Points 1 - 9)
# =============================================================================

def test_point_1_three_valued_evaluation_missing_cgpa():
    """Point 1: Missing CGPA must return UNKNOWN, never PASS or FAIL."""
    engine = CriteriaEngine()
    student = {"student_id": "STU_TEST_1", "name": "Test Missing", "department": "Computer Science", "cgpa": None}
    rules = [
        CriteriaRule(field="cgpa", operator=">=", value="8.0", unit="grade_point", rule_type="required")
    ]
    eval_res = engine.evaluate_student(student, rules)
    assert eval_res.overall_outcome == EvaluationOutcome.UNKNOWN
    assert "cannot be determined: CGPA missing" in eval_res.summary_reason
    assert len(eval_res.unknown_criteria) == 1
    assert len(eval_res.passed_criteria) == 0
    assert len(eval_res.failed_criteria) == 0


def test_point_2_all_ten_operators():
    """Point 2: Criteria engine correctly evaluates all 10 supported operators."""
    engine = CriteriaEngine()
    student = {
        "student_id": "STU_OPS",
        "name": "Operator Test",
        "cgpa": 8.5,
        "attendance": 80.0,
        "standing_arrears": 0,
        "coding_score": 85.0,
        "department": "Computer Science",
        "skills": ["Python:advanced", "SQL:intermediate", "Docker"],
    }

    # Test >=, >, <=, <, ==, !=
    assert engine.evaluate_criterion(student, CriteriaRule(field="cgpa", operator=">=", value="8.5")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="cgpa", operator=">", value="8.5")).outcome == EvaluationOutcome.FAIL
    assert engine.evaluate_criterion(student, CriteriaRule(field="cgpa", operator="<=", value="8.5")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="cgpa", operator="<", value="8.5")).outcome == EvaluationOutcome.FAIL
    assert engine.evaluate_criterion(student, CriteriaRule(field="standing_arrears", operator="==", value="0")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="standing_arrears", operator="!=", value="0")).outcome == EvaluationOutcome.FAIL

    # Test between
    assert engine.evaluate_criterion(student, CriteriaRule(field="coding_score", operator="between", value="80, 90")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="coding_score", operator="between", value="86, 95")).outcome == EvaluationOutcome.FAIL

    # Test in
    assert engine.evaluate_criterion(student, CriteriaRule(field="department", operator="in", value="Computer Science;Information Technology")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="department", operator="in", value="Mechanical;Civil")).outcome == EvaluationOutcome.FAIL

    # Test contains
    assert engine.evaluate_criterion(student, CriteriaRule(field="skills", operator="contains", value="Python")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="skills", operator="contains", value="Rust")).outcome == EvaluationOutcome.FAIL

    # Test has_skill_level>=
    assert engine.evaluate_criterion(student, CriteriaRule(field="skills", operator="has_skill_level>=", value="Python:intermediate")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="skills", operator="has_skill_level>=", value="Python:expert")).outcome == EvaluationOutcome.FAIL


def test_point_2_unknown_field_handling():
    """Point 2: Unknown field returns UNKNOWN and states 'not evaluated'."""
    engine = CriteriaEngine()
    student = {"student_id": "STU_UNK", "cgpa": 8.0}
    rule = CriteriaRule(field="leadership_index", operator=">=", value="75", rule_type="required")
    res = engine.evaluate_criterion(student, rule)
    assert res.outcome == EvaluationOutcome.UNKNOWN
    assert "not evaluated: field 'leadership_index' unknown" in res.reason


def test_point_3_ordinal_proficiency_comparison():
    """Point 3: Ordinal proficiency comparison using config/proficiency.yaml rank scale."""
    scale = ProficiencyScale()
    assert scale.get_rank("beginner") == 1
    assert scale.get_rank("intermediate") == 2
    assert scale.get_rank("advanced") == 3
    assert scale.get_rank("expert") == 4
    assert scale.compare("advanced", "intermediate") == 1
    assert scale.compare("intermediate", "intermediate") == 0
    assert scale.compare("beginner", "advanced") == -1


def test_point_4_boundary_semantics():
    """Point 4: Boundary semantics follow inclusive rules (>= cutoff is eligible)."""
    engine = CriteriaEngine()
    student = {"student_id": "STU_BOUND", "cgpa": 8.00, "attendance": 75.0}
    # Exact cutoff: 8.00 >= 8.00 -> PASS
    res_cgpa = engine.evaluate_criterion(student, CriteriaRule(field="cgpa", operator=">=", value="8.00"))
    assert res_cgpa.outcome == EvaluationOutcome.PASS
    # Exact cutoff: 75.0 >= 75.0 -> PASS
    res_att = engine.evaluate_criterion(student, CriteriaRule(field="attendance", operator=">=", value="75.0"))
    assert res_att.outcome == EvaluationOutcome.PASS


def test_point_5_numeric_normalization():
    """Point 5: Normalize percentage, ratio, and comma formats deterministically."""
    assert normalize_numeric("85.5%") == 85.5
    assert normalize_numeric("9.4/10") == 9.4
    assert normalize_numeric("1,250.0") == 1250.0
    assert normalize_numeric(8.75) == 8.75
    assert normalize_numeric(None) is None
    assert normalize_numeric("invalid") is None


def test_point_6_conflicting_duplicates_detection():
    """Point 6: Conflicting duplicates in attendance report conflict and cite both records."""
    conn = get_db_connection("tests/fixtures/scenario_db/scenario.db")
    try:
        res = query_student_attendance("STU055", conn=conn)
        ans, citations = compose_deterministic_answer(res, "What is attendance for STU055 in CS301?")
        assert "Conflicting" in ans
        assert "70" in ans
        assert "85" in ans
        assert len(citations) >= 2
    finally:
        conn.close()


def test_point_7_zero_rows_no_records_found():
    """Point 7: Zero rows for student skills reports 'no records found', not '0 skills'."""
    conn = get_db_connection("tests/fixtures/scenario_db/scenario.db")
    try:
        res = query_student_skill_gap("STU058", required_skills=["Python", "SQL"], conn=conn)
        ans, _ = compose_deterministic_answer(res, "What are the technical skills for STU058?")
        assert "No technical skill records found for student STU058" in ans
        assert "0 skills" not in ans
        assert "0%" not in ans
    finally:
        conn.close()


def test_point_8_empty_query_results_code_generated_citation():
    """Point 8: Empty query results generate db:<view> citation with '0 of N rows matched'."""
    conn = get_db_connection("tests/fixtures/scenario_db/scenario.db")
    try:
        res = query_students_by_cgpa_threshold(threshold=9.9, operator=">=", conn=conn)
        assert res.row_count == 0
        assert len(res.custom_citations) == 1
        assert res.custom_citations[0]["record_id"] == "db:v_students"
        ans, citations = compose_deterministic_answer(res, "List students with CGPA >= 9.9")
        assert "0 of" in ans
        assert "matched" in ans
        assert citations[0].record_id == "db:v_students"
    finally:
        conn.close()


def test_point_9_active_vs_historical_arrears():
    """Point 9: Arrears report specifies standing_arrears field used."""
    conn = get_db_connection("tests/fixtures/scenario_db/scenario.db")
    try:
        res = query_student_grades("STU059", conn=conn)
        ans, _ = compose_deterministic_answer(res, "Grades and arrears for STU059")
        assert "standing_arrears" in ans
        assert "0 active standing" in ans
        assert "1 historical" in ans
    finally:
        conn.close()


def test_point_2_all_canonical_columns_as_fields():
    """Point 2: Any canonical column can be evaluated as a field:
    (CGPA, 10th/12th %, arrears, branch, education gap, attendance, coding score, projects, communication, skills).
    """
    engine = CriteriaEngine()
    student = {
        "student_id": "STU_CANONICAL",
        "name": "Canonical Student",
        "cgpa": 8.75,
        "tenth_percentage": 88.0,
        "twelfth_percentage": 92.5,
        "active_arrears": 0,
        "standing_arrears": 0,
        "historical_arrears": 1,
        "branch": "Computer Science",
        "department": "Computer Science",
        "education_gap": 0,
        "attendance": 84.0,
        "coding_score": 92.0,
        "projects": ["Autonomous Drone", "Smart Agriculture"],
        "communication": 4.5,
        "skills": ["Python:advanced", "SQL:intermediate", "Docker:intermediate"],
    }

    # CGPA
    assert engine.evaluate_criterion(student, CriteriaRule(field="cgpa", operator=">=", value="8.0")).outcome == EvaluationOutcome.PASS
    # 10th %
    assert engine.evaluate_criterion(student, CriteriaRule(field="tenth_percentage", operator=">=", value="80.0")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="10th%", operator=">=", value="90.0")).outcome == EvaluationOutcome.FAIL
    # 12th %
    assert engine.evaluate_criterion(student, CriteriaRule(field="twelfth_percentage", operator=">=", value="90.0")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="12th", operator=">", value="95.0")).outcome == EvaluationOutcome.FAIL
    # Arrears
    assert engine.evaluate_criterion(student, CriteriaRule(field="active_arrears", operator="==", value="0")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="historical_arrears", operator="<=", value="1")).outcome == EvaluationOutcome.PASS
    # Branch
    assert engine.evaluate_criterion(student, CriteriaRule(field="branch", operator="in", value="Computer Science;Information Technology")).outcome == EvaluationOutcome.PASS
    # Education Gap
    assert engine.evaluate_criterion(student, CriteriaRule(field="education_gap", operator="<=", value="1")).outcome == EvaluationOutcome.PASS
    # Attendance
    assert engine.evaluate_criterion(student, CriteriaRule(field="attendance", operator=">=", value="75.0")).outcome == EvaluationOutcome.PASS
    # Coding Score
    assert engine.evaluate_criterion(student, CriteriaRule(field="coding_score", operator=">=", value="85.0")).outcome == EvaluationOutcome.PASS
    # Projects
    assert engine.evaluate_criterion(student, CriteriaRule(field="projects", operator=">=", value="2")).outcome == EvaluationOutcome.PASS
    assert engine.evaluate_criterion(student, CriteriaRule(field="projects", operator="contains", value="Drone")).outcome == EvaluationOutcome.PASS
    # Communication
    assert engine.evaluate_criterion(student, CriteriaRule(field="communication", operator=">=", value="4.0")).outcome == EvaluationOutcome.PASS
    # Skills
    assert engine.evaluate_criterion(student, CriteriaRule(field="skills", operator="has_skill_level>=", value="Python:intermediate")).outcome == EvaluationOutcome.PASS


def test_point_2_missing_criteria_reported_as_not_required():
    """Point 2: Missing criterion means 'not required', stated."""
    engine = CriteriaEngine()
    student = {
        "student_id": "STU_CRIT",
        "name": "Criteria Student",
        "cgpa": 8.5,
        "department": "Computer Science",
        "attendance": 80.0,
    }
    # Company with only CGPA rule specified
    rules = [
        CriteriaRule(field="cgpa", operator=">=", value="8.0", rule_type="required")
    ]
    eval_res = engine.evaluate_student(student, rules)
    assert eval_res.overall_outcome == EvaluationOutcome.PASS
    # Missing canonical criteria must be tracked as "not required"
    assert any("tenth_percentage: not required" in u for u in eval_res.unrequired_criteria)
    assert any("twelfth_percentage: not required" in u for u in eval_res.unrequired_criteria)
    assert any("education_gap: not required" in u for u in eval_res.unrequired_criteria)
    assert any("projects: not required" in u for u in eval_res.unrequired_criteria)
    assert any("communication: not required" in u for u in eval_res.unrequired_criteria)


# =============================================================================
# 2. Property-Based Testing: Random Rules vs Plain-Pandas Oracle
# =============================================================================

class PandasOracle:
    """Plain-pandas reference implementation for criteria evaluation."""

    def __init__(self, proficiency_scale: ProficiencyScale):
        self.scale = proficiency_scale

    def evaluate_row(self, row: pd.Series, rule: CriteriaRule) -> EvaluationOutcome:
        field = rule.field
        op = rule.operator
        val = rule.value

        # Canonical aliases mapping
        canonical_map = {
            "branch": "department",
            "standing_arrears": "active_arrears",
            "arrears": "active_arrears",
            "technical_skills": "skills",
            "coding": "coding_score",
            "coding_percentile": "coding_score",
        }
        effective_field = canonical_map.get(field, field)

        # 1. Unknown field check
        if effective_field not in CANONICAL_FIELDS and effective_field not in (
            "cgpa", "attendance", "department", "active_arrears", "standing_arrears",
            "coding_score", "skills", "projects", "communication", "education_gap",
            "tenth_percentage", "twelfth_percentage"
        ):
            return EvaluationOutcome.UNKNOWN

        raw = row.get(effective_field)
        if raw is None or (isinstance(raw, float) and pd.isna(raw)):
            return EvaluationOutcome.UNKNOWN

        # 2. Operator evaluation
        if op in (">=", ">", "<=", "<", "==", "!="):
            try:
                if effective_field in ("projects", "skills") and isinstance(raw, (list, tuple, set)):
                    num_student = float(len(raw))
                else:
                    num_student = float(str(raw).replace("%", "").replace(",", ""))
                num_target = float(str(val).replace("%", "").replace(",", ""))
            except (ValueError, TypeError):
                return EvaluationOutcome.UNKNOWN

            if op == ">=":
                return EvaluationOutcome.PASS if num_student >= num_target else EvaluationOutcome.FAIL
            elif op == ">":
                return EvaluationOutcome.PASS if num_student > num_target else EvaluationOutcome.FAIL
            elif op == "<=":
                return EvaluationOutcome.PASS if num_student <= num_target else EvaluationOutcome.FAIL
            elif op == "<":
                return EvaluationOutcome.PASS if num_student < num_target else EvaluationOutcome.FAIL
            elif op == "==":
                return EvaluationOutcome.PASS if abs(num_student - num_target) < 1e-6 else EvaluationOutcome.FAIL
            elif op == "!=":
                return EvaluationOutcome.PASS if abs(num_student - num_target) >= 1e-6 else EvaluationOutcome.FAIL

        elif op == "between":
            parts = [float(p.strip()) for p in str(val).split(",") if p.strip()]
            num_student = float(str(raw).replace("%", "").replace(",", ""))
            return EvaluationOutcome.PASS if (parts[0] <= num_student <= parts[1]) else EvaluationOutcome.FAIL

        elif op == "in":
            targets = [t.strip().lower() for t in str(val).split(";") if t.strip()]
            return EvaluationOutcome.PASS if str(raw).strip().lower() in targets else EvaluationOutcome.FAIL

        elif op == "contains":
            target = str(val).strip().lower()
            if isinstance(raw, (list, tuple, set)):
                has_it = any(target in str(s).lower() or target == str(s).split(":")[0].strip().lower() for s in raw)
            else:
                has_it = target in str(raw).lower()
            return EvaluationOutcome.PASS if has_it else EvaluationOutcome.FAIL

        elif op == "has_skill_level>=":
            req_skill, req_lvl = [p.strip() for p in val.split(":")][:2]
            skills_dict = {}
            raw_list = raw if isinstance(raw, list) else str(raw).split(",")
            for item in raw_list:
                item_str = str(item).strip()
                if ":" in item_str:
                    sname, slvl = item_str.split(":", 1)
                    skills_dict[sname.strip().lower()] = slvl.strip().lower()
                else:
                    skills_dict[item_str.lower()] = "intermediate"

            if req_skill.lower() not in skills_dict:
                return EvaluationOutcome.FAIL

            student_lvl = skills_dict[req_skill.lower()]
            s_rank = self.scale.get_rank(student_lvl)
            r_rank = self.scale.get_rank(req_lvl)
            if s_rank is None or r_rank is None:
                return EvaluationOutcome.UNKNOWN
            return EvaluationOutcome.PASS if s_rank >= r_rank else EvaluationOutcome.FAIL

        return EvaluationOutcome.UNKNOWN

    def evaluate_student_all_rules(self, row: pd.Series, rules: List[CriteriaRule]) -> EvaluationOutcome:
        has_fail = False
        has_unknown = False
        for r in rules:
            if r.rule_type != "required":
                continue
            res = self.evaluate_row(row, r)
            if res == EvaluationOutcome.FAIL:
                has_fail = True
            elif res == EvaluationOutcome.UNKNOWN:
                has_unknown = True

        if has_fail:
            return EvaluationOutcome.FAIL
        if has_unknown:
            return EvaluationOutcome.UNKNOWN
        return EvaluationOutcome.PASS


def test_property_based_engine_vs_pandas_oracle():
    """Property-based test: randomly generated rules & synthetic student DataFrame agree with plain-pandas oracle."""
    random.seed(42)
    engine = CriteriaEngine()
    oracle = PandasOracle(engine.proficiency)

    departments = ["Computer Science", "Information Technology", "Electronics", "Mechanical"]
    skills_pool = ["Python", "SQL", "Machine Learning", "Docker", "JavaScript"]
    projects_pool = ["Autonomous Drone", "Smart Health Monitor", "Cloud Infrastructure", "E-Commerce App"]
    levels = ["beginner", "intermediate", "advanced", "expert"]

    # Generate synthetic student population
    students_data = []
    for i in range(50):
        # 10% chance of missing CGPA, 10% chance of missing attendance
        cgpa_val = None if random.random() < 0.10 else round(random.uniform(6.0, 10.0), 2)
        att_val = None if random.random() < 0.10 else round(random.uniform(60.0, 100.0), 1)
        arrears_val = random.choice([0, 0, 0, 1, 2])
        coding_val = round(random.uniform(50.0, 100.0), 1)
        comm_val = round(random.uniform(2.0, 5.0), 1)
        tenth_val = round(random.uniform(65.0, 98.0), 1)
        twelfth_val = round(random.uniform(65.0, 98.0), 1)
        gap_val = random.choice([0, 0, 0, 1])
        dept_val = random.choice(departments)

        num_skills = random.randint(1, 4)
        chosen_skills = random.sample(skills_pool, num_skills)
        student_skills = [f"{s}:{random.choice(levels)}" for s in chosen_skills]

        num_projs = random.randint(0, 3)
        student_projs = random.sample(projects_pool, num_projs)

        students_data.append({
            "student_id": f"STU_PROP_{i:03d}",
            "name": f"Student {i}",
            "cgpa": cgpa_val,
            "attendance": att_val,
            "standing_arrears": arrears_val,
            "active_arrears": arrears_val,
            "coding_score": coding_val,
            "communication": comm_val,
            "tenth_percentage": tenth_val,
            "twelfth_percentage": twelfth_val,
            "education_gap": gap_val,
            "department": dept_val,
            "skills": student_skills,
            "projects": student_projs,
        })

    df = pd.DataFrame(students_data)

    # Generate random test rules
    rule_templates = [
        ("cgpa", ">=", lambda: str(round(random.uniform(7.0, 9.0), 2))),
        ("cgpa", ">", lambda: str(round(random.uniform(7.0, 8.5), 2))),
        ("cgpa", "<=", lambda: "10.0"),
        ("cgpa", "<", lambda: "10.0"),
        ("cgpa", "between", lambda: f"{round(random.uniform(6.0, 7.5), 1)}, {round(random.uniform(8.0, 9.5), 1)}"),
        ("standing_arrears", "==", lambda: "0"),
        ("standing_arrears", "<=", lambda: "1"),
        ("attendance", ">=", lambda: str(round(random.uniform(65.0, 85.0), 1))),
        ("attendance", "<=", lambda: "100.0"),
        ("coding_score", ">=", lambda: str(round(random.uniform(60.0, 90.0), 1))),
        ("communication", ">=", lambda: str(round(random.uniform(3.0, 4.5), 1))),
        ("education_gap", "<=", lambda: "1"),
        ("tenth_percentage", ">=", lambda: str(round(random.uniform(70.0, 85.0), 1))),
        ("twelfth_percentage", ">=", lambda: str(round(random.uniform(70.0, 85.0), 1))),
        ("projects", ">=", lambda: str(random.choice([1, 2]))),
        ("projects", "contains", lambda: "Drone"),
        ("department", "in", lambda: "Computer Science;Information Technology"),
        ("skills", "contains", lambda: random.choice(skills_pool)),
        ("skills", "has_skill_level>=", lambda: f"{random.choice(skills_pool)}:{random.choice(levels)}"),
        # Unknown field
        ("quantum_score", ">=", lambda: "90"),
    ]

    # Run 100 randomized property evaluations
    for trial in range(100):
        # Pick 1 to 4 random rules
        k = random.randint(1, 4)
        chosen_templates = random.sample(rule_templates, k)
        rules = [
            CriteriaRule(
                field=field,
                operator=op,
                value=gen_val(),
                rule_type="required",
                company_name="TestCorp",
            )
            for (field, op, gen_val) in chosen_templates
        ]

        # Pick random student row
        idx = random.randint(0, len(df) - 1)
        row = df.iloc[idx]
        stu_dict = row.to_dict()

        # Engine outcome
        engine_eval = engine.evaluate_student(stu_dict, rules)
        # Oracle outcome
        oracle_outcome = oracle.evaluate_student_all_rules(row, rules)

        assert engine_eval.overall_outcome == oracle_outcome, (
            f"Trial {trial} failed: Engine got {engine_eval.overall_outcome}, "
            f"Oracle got {oracle_outcome}.\nStudent: {stu_dict}\nRules: {[r.__dict__ for r in rules]}"
        )
