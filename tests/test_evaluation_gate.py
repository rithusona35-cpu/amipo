"""Unit tests for Evaluation Gate and Test Case Dataset integrity (Step N5)."""

import json
from pathlib import Path
import pytest

from evaluation.run_eval import DEFAULT_THRESHOLDS, evaluate_gate_thresholds

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_test_cases_dataset_integrity():
    """Verify evaluation/test_cases.json meets Step N5 requirements."""
    test_cases_path = PROJECT_ROOT / "evaluation" / "test_cases.json"
    assert test_cases_path.exists(), "test_cases.json must exist"

    with open(test_cases_path, "r", encoding="utf-8") as f:
        cases = json.load(f)

    # 1. Must grow to 100+ cases
    assert len(cases) >= 100, f"Expected 100+ cases, found {len(cases)}"

    # 2. Check required categories (10 comprehensive categories)
    categories = {c.get("category") for c in cases}
    expected_categories = {
        "simple_document",
        "simple_database",
        "multi_source",
        "adversarial",
        "unknown",
        "clarification",
        "access_control",
        "multi_turn",
        "typos_and_shortforms",
        "paraphrases",
    }
    for ec in expected_categories:
        assert ec in categories, f"Missing expected category: {ec}"

    # 3. Check required schema fields for each case
    for case in cases:
        assert "id" in case, f"Missing id in case {case}"
        assert "category" in case, f"Missing category in case {case['id']}"
        assert "question" in case, f"Missing question in case {case['id']}"
        assert "expected_query_type" in case, f"Missing expected_query_type in case {case['id']}"
        assert "expected_source_record_ids" in case, f"Missing expected_source_record_ids in case {case['id']}"
        assert isinstance(case["expected_source_record_ids"], list)
        assert "expected_answer_contains" in case, f"Missing expected_answer_contains in case {case['id']}"
        assert isinstance(case["expected_answer_contains"], list)
        assert "expected_answer_not_contains" in case, f"Missing expected_answer_not_contains in case {case['id']}"
        assert isinstance(case["expected_answer_not_contains"], list)


def test_evaluation_gate_thresholds_passing():
    """Verify that satisfying all threshold targets yields PASS."""
    mock_metrics = {
        "router_accuracy_pct": 95.0,
        "answer_accuracy_pct": 88.0,
        "citation_validity_pct": 100.0,
        "hallucination_pct": 0.5,
        "false_refusal_pct": 3.0,
    }
    passed, violations = evaluate_gate_thresholds(mock_metrics, DEFAULT_THRESHOLDS)
    assert passed is True
    assert len(violations) == 0


def test_evaluation_gate_thresholds_failing():
    """Verify that regressing any threshold yields FAIL with clear violation messages."""
    mock_metrics = {
        "router_accuracy_pct": 89.0,  # Below 92.0%
        "answer_accuracy_pct": 80.0,  # Below 85.0%
        "citation_validity_pct": 95.0, # Below 98.0%
        "hallucination_pct": 4.5,     # Above 2.0%
        "false_refusal_pct": 8.0,     # Above 5.0%
    }
    passed, violations = evaluate_gate_thresholds(mock_metrics, DEFAULT_THRESHOLDS)
    assert passed is False
    assert len(violations) == 5
    assert any("Router Accuracy" in v for v in violations)
    assert any("Answer Accuracy" in v for v in violations)
    assert any("Citation Validity" in v for v in violations)
    assert any("Hallucination Rate" in v for v in violations)
    assert any("False Refusal Rate" in v for v in violations)
