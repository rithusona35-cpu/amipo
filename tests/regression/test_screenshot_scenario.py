"""Regression test for the screenshot scenario: 'what is the least class stength'.

Prevents the 5 defects documented in docs/TRACE_STRENGTH.md:
1. Defect 1: Measure substitution (asked least/min, returned total).
2. Defect 2: Dimension silent substitution ('class' unavailable, silently substituted).
3. Defect 3: Ungrounded numbers (1112 and 1096 stated without citations).
4. Defect 4: Spec alignment failure returned instead of blocked/corrected.
5. Defect 5: Unwarranted 0.98 confidence (must be capped at <= 0.50).
"""

import pytest
from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest


def test_screenshot_query_dimension_unavailable_and_capped():
    """Screenshot query 'what is the least class stength' must state that 'class' is not recorded,

    provide available counts, cite all numbers, and cap confidence at <= 0.50.
    """
    req = AskRequest(question="what is the least class stength", user_id="DIR001")
    res = answer_question(req)

    # 1. Must be DATABASE_QUERY
    assert res.query_type == "DATABASE_QUERY"

    # 2. Defect 1 & 2: Must explicitly acknowledge dimension unavailability, not substitute total
    assert "not recorded" in res.answer.lower() or "not contain" in res.answer.lower()
    assert "class" in res.answer.lower()

    # 3. Must provide available alternative dimensions (department and section)
    assert "department" in res.answer.lower()
    assert "section" in res.answer.lower()
    assert "computer science (7)" in res.answer.lower()
    assert "section a (734)" in res.answer.lower()

    # 4. Defect 3: Every claim must be cited with code-generated aggregate records
    c_ids = {s.record_id for s in res.sources}
    assert "schema:dimension_unsupported_class" in c_ids
    assert any(cid in c_ids for cid in ("agg:v_students:count:department", "v_students:department_counts"))
    assert any(cid in c_ids for cid in ("agg:v_admitted_students:count:section", "v_admitted_students:section_counts"))

    # 5. Defect 5: Confidence must never exceed the 0.50 cap
    assert res.confidence <= 0.50

    # 6. Must NOT claim 1112 or 1096 as the answer to "least class strength"
    assert "the least class strength is 1112" not in res.answer.lower()
    assert "the least class strength is 1096" not in res.answer.lower()


def test_screenshot_query_canonical_spelling_regression():
    """Corrected spelling 'what is the least class strength' must behave identically."""
    req = AskRequest(question="what is the least class strength", user_id="DIR001")
    res = answer_question(req)

    assert res.query_type == "DATABASE_QUERY"
    assert "not recorded" in res.answer.lower() or "not contain" in res.answer.lower()
    assert res.confidence <= 0.50
    assert any("schema:dimension_unsupported_class" in s.record_id for s in res.sources)

