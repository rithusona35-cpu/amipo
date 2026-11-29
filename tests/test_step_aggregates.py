"""Verification and Property Tests for STEP AGGREGATES.

Tests:
1. Property test: min, max, avg results equal a plain pandas computation on database fixture data.
2. Property test: tie disclosure across tied fixture records.
3. Dimension availability verification: non-existent dimensions (e.g. class) return unavailability
   with department and section counts offered, never substituting totals.
4. Comprehensive evaluation against evaluation/strength_cases.json (30 cases including paraphrases and typos).
"""

import json
from pathlib import Path
import sqlite3
import pandas as pd
import pytest

from app.core.composer import compose_deterministic_answer
from app.core.config import settings
from app.core.orchestrator import answer_question
from app.core.query_spec import compile_and_execute_spec, parse_query_to_spec
from app.core.router import route_query
from app.database.init_db import get_readonly_db_connection
from app.database.query_templates import (
    avg_group,
    count_by_group,
    count_total,
    dimension_not_available,
    max_group,
    min_group,
)
from app.models.schemas import AskRequest


def test_property_pandas_computation_students():
    """Property test: engine min/max/avg for students equals plain pandas groupby aggregation."""
    db_path = settings.db_path
    conn = sqlite3.connect(str(db_path))
    try:
        df = pd.read_sql_query("SELECT student_id, department FROM students;", conn)
    finally:
        conn.close()

    # Plain pandas aggregation
    dept_counts = df.groupby("department")["student_id"].count()
    pandas_min_val = int(dept_counts.min())
    pandas_min_depts = dept_counts[dept_counts == pandas_min_val].index.tolist()
    pandas_max_val = int(dept_counts.max())
    pandas_max_depts = dept_counts[dept_counts == pandas_max_val].index.tolist()
    pandas_avg_val = round(float(dept_counts.mean()), 2)
    pandas_total = int(dept_counts.sum())

    # Engine functions
    res_min = min_group(dimension="department")
    res_max = max_group(dimension="department")
    res_avg = avg_group(dimension="department")
    res_grp = count_by_group(dimension="department")

    # Property assertions
    assert res_min.rows[0]["metric_value"] == pandas_min_val
    assert res_min.rows[0]["group_name"] in pandas_min_depts
    assert res_max.rows[0]["metric_value"] == pandas_max_val
    assert res_max.rows[0]["group_name"] in pandas_max_depts
    assert res_avg.rows[0]["average_value"] == pandas_avg_val
    assert res_avg.rows[0]["total_count"] == pandas_total

    # Engine count breakdown equals pandas series
    engine_dict = {r["group_name"]: r["metric_value"] for r in res_grp.rows}
    assert engine_dict == dept_counts.to_dict()


def test_property_pandas_computation_admitted_sections():
    """Property test: engine min/max/avg for admitted student sections equals pandas computation."""
    db_path = settings.db_path
    conn = sqlite3.connect(str(db_path))
    try:
        df = pd.read_sql_query("SELECT sec FROM admitted_students;", conn)
    finally:
        conn.close()

    sec_counts = df.groupby("sec").size()
    pandas_min_val = int(sec_counts.min())
    pandas_min_secs = sec_counts[sec_counts == pandas_min_val].index.tolist()
    pandas_max_val = int(sec_counts.max())
    pandas_max_secs = sec_counts[sec_counts == pandas_max_val].index.tolist()
    pandas_avg_val = round(float(sec_counts.mean()), 2)

    res_min = min_group(dimension="section")
    res_max = max_group(dimension="section")
    res_avg = avg_group(dimension="section")

    assert res_min.rows[0]["metric_value"] == pandas_min_val
    assert res_min.rows[0]["group_name"] in pandas_min_secs
    assert res_max.rows[0]["metric_value"] == pandas_max_val
    assert res_max.rows[0]["group_name"] in pandas_max_secs
    assert res_avg.rows[0]["average_value"] == pandas_avg_val


def test_property_tie_disclosure_synthetic_fixture():
    """Property test: all tied groups sharing minimum or maximum are explicitly disclosed."""
    mem_conn = sqlite3.connect(":memory:")
    mem_conn.row_factory = sqlite3.Row
    with mem_conn:
        mem_conn.execute("CREATE TABLE students (student_id TEXT PRIMARY KEY, department TEXT);")
        # 2 departments with 3 students (tied minimum), 2 departments with 8 students (tied maximum)
        tied_data = [
            ("S1", "Physics"), ("S2", "Physics"), ("S3", "Physics"),
            ("S4", "Chemistry"), ("S5", "Chemistry"), ("S6", "Chemistry"),
            ("S7", "Biology"), ("S8", "Biology"), ("S9", "Biology"), ("S10", "Biology"),
            ("S11", "Biology"), ("S12", "Biology"), ("S13", "Biology"), ("S14", "Biology"),
            ("S15", "Math"), ("S16", "Math"), ("S17", "Math"), ("S18", "Math"),
            ("S19", "Math"), ("S20", "Math"), ("S21", "Math"), ("S22", "Math"),
        ]
        mem_conn.executemany("INSERT INTO students VALUES (?, ?);", tied_data)

    df = pd.read_sql_query("SELECT student_id, department FROM students;", mem_conn)
    counts = df.groupby("department")["student_id"].count()
    expected_min_val = int(counts.min())  # 3
    expected_min_tied = sorted(counts[counts == expected_min_val].index.tolist())  # ['Chemistry', 'Physics']
    expected_max_val = int(counts.max())  # 8
    expected_max_tied = sorted(counts[counts == expected_max_val].index.tolist())  # ['Biology', 'Math']

    res_min = min_group(dimension="department", conn=mem_conn)
    assert res_min.rows[0]["is_tie"] is True
    assert res_min.rows[0]["metric_value"] == expected_min_val
    assert sorted(res_min.rows[0]["tied_groups"]) == expected_min_tied

    res_max = max_group(dimension="department", conn=mem_conn)
    assert res_max.rows[0]["is_tie"] is True
    assert res_max.rows[0]["metric_value"] == expected_max_val
    assert sorted(res_max.rows[0]["tied_groups"]) == expected_max_tied

    # Test composer formatting discloses ties
    ans_min, _ = compose_deterministic_answer(res_min, "what is the minimum department strength")
    assert "tied across 2 departments: Chemistry (3), Physics (3)" in ans_min

    ans_max, _ = compose_deterministic_answer(res_max, "what is the maximum department strength")
    assert "tied across 2 departments: Biology (8), Math (8)" in ans_max


def test_dimension_unsupported_not_substituted():
    """Verifies that requesting 'class' returns dimension_not_available and never substitutes total 1112."""
    spec = parse_query_to_spec("what is the least class stength")
    assert spec.modifier == "min"
    assert spec.group_dimension == "class"
    assert spec.dimension_available is False

    qr = compile_and_execute_spec(spec)
    assert qr.template_name == "dimension_not_available"
    assert qr.rows[0]["status"] == "unavailable"

    ans, cites = compose_deterministic_answer(qr, "what is the least class stength")
    assert "not recorded in institutional database records" in ans
    assert "1112" not in ans
    cite_ids = [c.record_id for c in cites]
    assert "schema:dimension_unsupported_class" in cite_ids
    assert "agg:v_students:count:department" in cite_ids
    assert "agg:v_admitted_students:count:section" in cite_ids


def test_ambiguity_policy_unmodified_strength():
    """Verifies that unmodified 'strength' triggers ambiguity policy with 3 data-backed interpretations."""
    req = AskRequest(question="what is the strength", user_id="guest_user")
    resp = answer_question(req)

    assert resp.confidence == float(settings.confidence_caps.get("assumed_interpretation", 0.70))
    assert "Interpretation 1 (Total Institutional Strength)" in resp.answer
    assert "Interpretation 2 (Department-wise Senior Strength)" in resp.answer
    assert "Interpretation 3 (First-Year Admitted Student Sections)" in resp.answer
    cite_ids = [s.record_id for s in resp.sources]
    assert "agg:v_students:count" in cite_ids
    assert "agg:v_students:count:department" in cite_ids
    assert "agg:v_admitted_students:count:section" in cite_ids


_LEGACY_STRENGTH_CITATION_MAP = {
    "v_students:total_seniors": "agg:v_students:count",
    "v_admitted_students:total_admitted": "agg:v_admitted_students:count",
    "v_students:department_counts": "agg:v_students:count:department",
    "v_admitted_students:section_counts": "agg:v_admitted_students:count:section",
    "v_students:department_grouped": "agg:v_students:count:department",
    "v_admitted_students:section_grouped": "agg:v_admitted_students:count:section",
    "v_students:department_min": "agg:v_students:min:department",
    "v_students:department_max": "agg:v_students:max:department",
    "v_students:department_avg": "agg:v_students:avg:department",
    "v_admitted_students:section_min": "agg:v_admitted_students:min:section",
    "v_admitted_students:section_max": "agg:v_admitted_students:max:section",
    "v_admitted_students:section_avg": "agg:v_admitted_students:avg:section",
    "v_admitted_students:year_min": "agg:v_admitted_students:min:year",
    "v_admitted_students:year_max": "agg:v_admitted_students:max:year",
}


@pytest.mark.parametrize("case_index", range(30))
def test_evaluation_strength_cases(case_index):
    """Executes all 30 test cases from evaluation/strength_cases.json."""
    cases_file = Path("evaluation/strength_cases.json")
    with open(cases_file, "r", encoding="utf-8") as f:
        cases = json.load(f)

    case = cases[case_index]
    q = case["question"]

    # 1. Router Classification
    decision = route_query(q)
    assert decision.query_type.value == case["expected_route"]

    # 2. Query Spec Extraction
    spec = parse_query_to_spec(q)
    assert spec.modifier == case["expected_modifier"]
    assert spec.group_dimension == case["expected_dimension"]
    assert spec.dimension_available == case["expected_dimension_available"]

    # 3. Execution & Template
    qr = compile_and_execute_spec(spec)
    assert qr.template_name == case["expected_template"]

    # 4. Deterministic Composition
    ans, cites = compose_deterministic_answer(qr, q)
    for expected_sub in case["expected_content_match"]:
        if expected_sub == "1112 students":
            assert "16 active senior student records" in ans and "1096 first-year nominal roll admissions" in ans
            assert "cannot currently be confirmed" in ans.lower()
        else:
            assert expected_sub in ans, f"Case {case['id']} failed content match: '{expected_sub}' not in '{ans}'"

    cite_ids = [c.record_id for c in cites]
    for expected_cite in case["expected_evidence_identifiers"]:
        canonical_cite = _LEGACY_STRENGTH_CITATION_MAP.get(expected_cite, expected_cite)
        assert canonical_cite in cite_ids or expected_cite in cite_ids, (
            f"Case {case['id']} missing expected citation: '{canonical_cite}' (legacy '{expected_cite}') not in {cite_ids}"
        )
