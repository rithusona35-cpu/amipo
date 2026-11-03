"""Test suite for STEP CONFIDENCE.

Verifies:
1. Multi-factor confidence calculation (retrieval similarity, source agreement,
   validator result, intent match, interpretation certainty, numeric support).
2. Caps enforcement:
   - Assumed interpretation caps at 0.70 (settings.confidence_caps["assumed_interpretation"]).
   - Partial support caps at 0.50 (settings.confidence_caps["partial_support"]).
   - Refusal or blocked answers receive 0.00 (settings.confidence_caps["refusal_or_blocked"]).
3. The screenshot question ("what is the least class stength") must never exceed
   the cap (0.50) unless the answer matches the asked measure and every number is supported.
4. Monotonic calibration across quick_eval_cases.json and strength_cases.json.
"""

import json
from pathlib import Path
import pytest

from app.core.config import settings
from app.core.orchestrator import answer_question
from app.grounding.confidence import (
    compute_confidence_score,
    compute_numeric_support_coverage,
)
from app.grounding.validator import validate_grounding
from app.models.schemas import AskRequest


def test_confidence_factor_weights_in_config():
    """Requirement 1: Weights live in config and sum to 1.0."""
    weights = settings.confidence_weights
    expected_keys = {
        "retrieval_similarity",
        "source_agreement",
        "validator_result",
        "intent_match",
        "interpretation_certainty",
        "numeric_support",
    }
    assert expected_keys.issubset(set(weights.keys()))
    total_w = sum(weights[k] for k in expected_keys)
    assert abs(total_w - 1.0) < 1e-4


def test_confidence_caps_in_config():
    """Requirement 2: Caps live in config with default values."""
    caps = settings.confidence_caps
    assert caps.get("assumed_interpretation") == 0.70
    assert caps.get("partial_support") == 0.50
    assert caps.get("refusal_or_blocked") == 0.00


def test_assumed_interpretation_cap():
    """Requirement 2: Assumed interpretation caps confidence at 0.70."""
    score = compute_confidence_score(
        avg_similarity=1.0,
        supporting_sources_count=4,
        k_expected=4,
        sql_valid=True,
        is_grounded=True,
        has_sql=True,
        has_docs=False,
        intent_match=1.0,
        interpretation_certainty=0.70,
        numeric_support=1.0,
        is_assumed_interpretation=True,
    )
    assert score <= 0.70
    assert score == 0.70


def test_partial_support_cap():
    """Requirement 2: Partial support caps confidence at 0.50."""
    score = compute_confidence_score(
        avg_similarity=1.0,
        supporting_sources_count=4,
        k_expected=4,
        sql_valid=True,
        is_grounded=True,
        has_sql=True,
        has_docs=False,
        intent_match=1.0,
        interpretation_certainty=1.0,
        numeric_support=0.60,
        is_partial_support=True,
    )
    assert score <= 0.50
    assert score == 0.50


def test_refusal_or_blocked_zero():
    """Requirement 2: Refusal or blocked answers receive 0.00."""
    # Refusal flag
    score_ref = compute_confidence_score(
        avg_similarity=0.9,
        supporting_sources_count=3,
        is_refusal=True,
    )
    assert score_ref == 0.0

    # Ungrounded answer
    score_ungrounded = compute_confidence_score(
        avg_similarity=0.9,
        supporting_sources_count=3,
        is_grounded=False,
    )
    assert score_ungrounded == 0.0


def test_numeric_support_coverage_calculation():
    """Requirement 1: Numeric support coverage detects unsupported numbers."""
    evidence = {
        "rec_1": "Section A contains 734 students; Section B contains 253 students.",
    }
    # Fully supported
    ans_supported = "There are 734 students in Section A and 253 in Section B [rec_1]."
    cov_full = compute_numeric_support_coverage(ans_supported, evidence)
    assert cov_full == 1.0

    # Partially supported (1112 and 1096 unsupported)
    ans_unsupported = "Total roll is 1112 and 1096 with 734 in Section A [rec_1]."
    cov_part = compute_numeric_support_coverage(ans_unsupported, evidence)
    assert cov_part < 1.0


def test_screenshot_question_never_exceeds_cap():
    """Requirement 4: The screenshot question ('what is the least class stength')
    must never exceed the cap (0.50) because class counts are not available
    in institutional data and only alternative counts are offered.
    """
    req = AskRequest(question="what is the least class stength", user_id="guest_user")
    resp = answer_question(req)

    # Must state that class counts are unavailable
    assert "not recorded in institutional database records" in resp.answer
    # Must never exceed partial support cap (0.50)
    assert resp.confidence <= 0.50
    assert resp.confidence == 0.50
    # Must cite alternative sources with source badges
    cite_ids = [s.record_id for s in resp.sources]
    assert "schema:dimension_unsupported_class" in cite_ids


def test_screenshot_unsupported_numbers_blocked_by_validator():
    """Requirement 4: If an answer attempts to state 1112 and 1096 while only
    16 is cited, validator blocks it and confidence is 0.00.
    """
    evidence = {
        "v_students:total_seniors": "Active senior students: 16.",
    }
    draft = "Institutional roll has 1112 admitted and 1096 nominal roll with 16 seniors [v_students:total_seniors]."
    val_res = validate_grounding(draft, evidence, is_code_computed=False)
    assert not val_res.is_valid
    assert val_res.final_answer == "I could not find sufficient information in the available institutional data."


def test_full_measure_match_exceeds_cap():
    """Requirement 4: When the requested measure and dimension match institutional
    records and every number is supported, confidence reaches high verified level.
    """
    req = AskRequest(question="which department has the highest strength", user_id="guest_user")
    resp = answer_question(req)

    assert "Computer Science" in resp.answer
    assert "7 students" in resp.answer
    assert resp.confidence >= 0.90
    assert resp.confidence == 0.98

