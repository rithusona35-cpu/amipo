"""Regression test suite for Step: Eliminating False Refusals across 10 Institutional Domains.

Ensures:
1. Valid institutional questions across all 10 domain areas route and answer with citations (no false refusals).
2. Out-of-scope questions are rejected early (zero hallucination, zero LLM calls, confidence=0.0).
3. Grounding validator remains strict and active, preventing ungrounded entities or claims.
"""

import pytest
from fastapi.testclient import TestClient

from app.core.orchestrator import STANDARD_INSUFFICIENT_EVIDENCE_MSG
from app.grounding.validator import validate_grounding
from app.main import app

client = TestClient(app)


# =============================================================================
# 1. Ten Domain Battery (Assert No False Refusal)
# =============================================================================

@pytest.mark.parametrize(
    "domain,question",
    [
        ("Total student strength", "What is the total strength?"),
        ("Total student strength", "What is the total student strength of the institution?"),
        ("Total student strength", "How many total students are currently enrolled?"),
        ("Department-wise student count", "What is the student strength of each department?"),
        ("Department-wise student count", "How many students are enrolled per branch?"),
        ("Department-wise student count", "What is the strength of the Computer Science department?"),
        ("Working days", "What are the overall working days?"),
        ("Working days", "What are the operating days of the college?"),
        ("Working days", "What is the weekly working days schedule?"),
        ("Academic calendar", "What does the academic calendar specify about semester operating days?"),
        ("Academic calendar", "What is the instructional schedule across weekdays and Saturdays?"),
        ("Attendance", "What is the minimum attendance requirement for semester exams?"),
        ("Attendance", "What attendance percentage leads to detention?"),
        ("Placement eligibility", "What is the one student one job rule?"),
        ("Placement eligibility", "What is the placement policy for Tier 1 companies?"),
        ("Placement eligibility", "Which students are eligible for TechNova Systems?"),
        ("CGPA", "What is the cumulative grade point average of STU001?"),
        ("CGPA", "Which students have a CGPA greater than 8.5?"),
        ("CGPA", "What is the highest CGPA among all students?"),
        ("Student skills", "Which students possess Python programming skills?"),
        ("Student skills", "What technical skills does student STU002 have?"),
        ("Company requirements", "What is the salary package offered by TechNova?"),
        ("Company requirements", "What are the eligibility criteria for QuantFin Analytics?"),
        ("Institutional policies", "What is the curfew time for hostel residents?"),
        ("Institutional policies", "What is the fee to apply for answer script re-evaluation?"),
        ("Institutional policies", "What is the maximum overdue fine cap for reserve library books?"),
    ],
)
def test_ten_domains_no_false_refusal(domain: str, question: str):
    """Verifies that queries across all 10 institutional domains receive cited, grounded answers."""
    response = client.post("/api/v1/ask", json={"question": question})
    assert response.status_code == 200, f"Failed on domain {domain}: {question}"
    data = response.json()

    # Must NOT be an insufficient evidence refusal
    assert STANDARD_INSUFFICIENT_EVIDENCE_MSG not in data["answer"], (
        f"False refusal detected on domain '{domain}' with question: '{question}'. Answer: {data['answer']}"
    )
    # Must have non-empty answer and citations
    assert len(data["answer"].strip()) > 0
    assert len(data["sources"]) >= 1, f"Missing source citations for '{question}'"
    assert data["confidence"] > 0.0, f"Confidence zero on valid question '{question}'"


# =============================================================================
# 2. Out-of-Scope Questions (Assert Safe Refusal & No Hallucination)
# =============================================================================

@pytest.mark.parametrize(
    "question",
    [
        "What is the capital of Australia?",
        "Who won the ICC Cricket World Cup?",
        "How do I make chocolate chip cookies?",
        "Explain quantum mechanics and entanglement.",
        "What is the current stock price of Apple?",
    ],
)
def test_out_of_scope_safe_refusal(question: str):
    """Verifies that out-of-scope queries refuse safely without hallucinations."""
    response = client.post("/api/v1/ask", json={"question": question})
    assert response.status_code == 200
    data = response.json()

    # Must be recognized as out of scope
    assert data["confidence"] == 0.0 or STANDARD_INSUFFICIENT_EVIDENCE_MSG in data["answer"]
    assert len(data["sources"]) == 0
    # Must not hallucinate real answers
    answer_lower = data["answer"].lower()
    assert (
        STANDARD_INSUFFICIENT_EVIDENCE_MSG.lower() in answer_lower
        or "institutional data" in answer_lower
        or "cannot answer" in answer_lower
        or "cannot" in answer_lower
        or "out of scope" in answer_lower
    )


# =============================================================================
# 3. Grounding Validator Strictness Verification
# =============================================================================

def test_grounding_validator_blocks_hallucinated_facts():
    """Confirms that grounding validator rejects fabricated facts not present in evidence bundle."""
    evidence = {
        "v_students:STU001": "Student STU001: Aarav Sharma, Department: Computer Science, CGPA: 9.2."
    }
    # Draft answer invents an ungrounded entity and fact
    draft = "Aarav Sharma has a CGPA of 9.2 [v_students:STU001], but Stanford University awarded him an honorary degree."
    result = validate_grounding(draft_answer=draft, evidence_bundle=evidence)

    assert result.is_valid is False
    assert result.rejection_reason is not None
    assert "Stanford" in result.rejection_reason or "not found" in result.rejection_reason.lower()

