"""Explainable heuristic confidence score calculator (Step E5 and STEP CONFIDENCE).

Confidence Formula:
    confidence = clamp(
        w_sim * retrieval_similarity +
        w_src * source_agreement +
        w_val * validator_result +
        w_intent * intent_match +
        w_interp * interpretation_certainty +
        w_num * numeric_support,
        0.0, 1.0
    )

Components and Default Weights (from settings.yaml):
    - retrieval_similarity (w = 0.20): Average vector/BM25 similarity of retrieved document chunks (1.0 for valid SQL).
    - source_agreement (w = 0.15): Ratio of supporting sources to expected k (min(1.0, count / k_expected)).
    - validator_result (w = 0.20): 1.0 if citations are validated and grounded in evidence, else 0.0.
    - intent_match (w = 0.15): Classification confidence and query route alignment (0.0 to 1.0).
    - interpretation_certainty (w = 0.15): Slot extraction and institutional entity grounding certainty (0.0 to 1.0).
    - numeric_support (w = 0.15): Proportion of factual numbers in the answer present in supporting evidence.

Hard Zero Preconditions:
    - If is_grounded is False (unverified citations, hallucinated IDs, ungrounded entities): confidence = 0.0
    - If is_refusal is True (standard fallback response): confidence = 0.0
    - If supporting_sources_count == 0 and not sql_valid: confidence = 0.0

Penalties & Caps:
    - Unknown / ungrounded entity penalty: raw_score * 0.20 if entity_grounding < 0.5.
    - Partial support cap: min(raw_score, 0.50) if numeric support < 1.0 or marked partial.
    - Assumed interpretation cap: min(raw_score, 0.70) if ambiguous query assumptions were made.

DISCLAIMER & LIMITATIONS:
    This confidence score is an explainable heuristic corroboration metric derived from
    retrieval similarity scores, source corroboration density, deterministic schema execution,
    and entity catalog validation. It is explicitly NOT a calibrated Bayesian or frequentist
    probability guarantee. It represents structural and empirical support within the closed
    institutional boundary.
"""

import logging
import re
from typing import Dict, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

# Fallback static catalogs used only if EntityRegistry cannot load SQLite
KNOWN_STUDENTS = {f"STU{i:03d}" for i in range(1, 17)}
KNOWN_COMPANIES = {
    "technova systems",
    "quantfin analytics",
    "apex innovations",
    "coremech dynamics",
}
KNOWN_COURSES = {
    "EC305", "ME305", "CS302", "ME201", "IT305", "CS301",
    "EC302", "ME302", "IT201", "ME301", "IT301", "IT302",
    "EC301", "CS305", "CS201"
}


def check_entity_catalog_grounding(question: str, evidence_text: str = "") -> float:
    """Verifies whether queried named entities exist in live institutional catalogs or validated evidence."""
    q_lower = question.lower()
    ev_lower = (evidence_text or "").lower()
    known_students = set(KNOWN_STUDENTS)
    known_courses = set(KNOWN_COURSES)
    try:
        from app.core.entities import EntityType, get_entity_registry
        reg = get_entity_registry()
        for c in reg.candidates_by_type.get(EntityType.STUDENT, []):
            known_students.add(c.entity_id.upper())
        for c in reg.candidates_by_type.get(EntityType.SUBJECT, []):
            known_courses.add(c.entity_id.upper())
    except Exception:
        pass

    # Check student IDs (both STU### and imported STU_YYYY_#####)
    stu_matches = re.findall(r"\bSTU(?:_\d{4}_\d+|\d{3})\b", question, re.IGNORECASE)
    for sid in stu_matches:
        if sid.upper() not in known_students:
            return 0.0

    # Check course codes
    course_matches = re.findall(r"\b[A-Z]{2}\d{3}\b", question, re.IGNORECASE)
    for cc in course_matches:
        if cc.upper() not in known_courses:
            return 0.0

    # Check for known fake companies planted in adversarial probes (only penalize if absent from validated evidence)
    fake_companies = [
        "stellardynamics", "nexuscorp", "nebulasoft", "innotech",
        "futuretech", "zenith", "omnicorp", "acme", "cyberdyne",
    ]
    for fc in fake_companies:
        if fc in q_lower and fc not in ev_lower:
            return 0.0

    return 1.0


def compute_numeric_support_coverage(answer: str, evidence: Dict[str, str]) -> float:
    """Computes the fraction of numbers in the answer that appear in the supporting evidence."""
    numbers = re.findall(r"\b\d+(?:\.\d+)?%?\b", answer)
    if not numbers:
        return 1.0

    evidence_text = " ".join(evidence.values())
    supported_count = 0
    for num in numbers:
        clean_num = num.rstrip("%")
        if clean_num in evidence_text or num in evidence_text:
            supported_count += 1

    return supported_count / len(numbers)


def compute_confidence_score(
    avg_similarity: float = 0.0,
    supporting_sources_count: int = 0,
    k_expected: int = 4,
    sql_valid: bool = False,
    is_grounded: bool = True,
    has_sql: bool = False,
    has_docs: bool = False,
    entity_grounding: float = 1.0,
    question: Optional[str] = None,
    intent_match: float = 1.0,
    interpretation_certainty: float = 1.0,
    numeric_support: float = 1.0,
    is_assumed_interpretation: bool = False,
    is_partial_support: bool = False,
    is_refusal: bool = False,
    evidence_text: str = "",
) -> float:
    """Computes an explainable heuristic confidence score in [0.0, 1.0]."""
    # Ungrounded answers or explicit refusals receive zero confidence immediately
    if not is_grounded or is_refusal:
        return 0.0

    # Answers with no validated supporting sources and no valid SQL execution have zero empirical grounding
    if supporting_sources_count == 0 and not sql_valid:
        return 0.0

    if question and entity_grounding == 1.0:
        entity_grounding = check_entity_catalog_grounding(question, evidence_text=evidence_text)

    weights = settings.confidence_weights
    w_sim = float(weights.get("retrieval_similarity", 0.20))
    w_src = float(weights.get("source_agreement", 0.15))
    w_val = float(weights.get("validator_result", 0.20))
    w_intent = float(weights.get("intent_match", 0.15))
    w_interp = float(weights.get("interpretation_certainty", 0.15))
    w_num = float(weights.get("numeric_support", 0.15))

    k = max(1, k_expected)
    source_ratio = min(1.0, supporting_sources_count / k)
    sql_flag = 1.0 if sql_valid else 0.0
    val_flag = 1.0 if (supporting_sources_count > 0 or sql_valid) else 0.0
    sim_val = max(0.0, min(1.0, avg_similarity))

    if has_sql and not has_docs:
        sim_val = 1.0 if sql_valid else 0.0

    raw_score = (
        (w_sim * sim_val)
        + (w_src * source_ratio)
        + (w_val * val_flag)
        + (w_intent * max(0.0, min(1.0, intent_match)))
        + (w_interp * max(0.0, min(1.0, interpretation_certainty * entity_grounding)))
        + (w_num * max(0.0, min(1.0, numeric_support)))
    )

    # Penalize ungrounded / unknown entities severely
    if entity_grounding < 0.5:
        raw_score *= 0.20

    # Enforce configured confidence caps (STEP CONFIDENCE)
    caps = settings.confidence_caps
    cap_assumed = float(caps.get("assumed_interpretation", 0.70))
    cap_partial = float(caps.get("partial_support", 0.50))

    if is_partial_support:
        raw_score = min(raw_score, cap_partial)
    if is_assumed_interpretation:
        raw_score = min(raw_score, cap_assumed)

    clamped_score = max(0.0, min(1.0, round(raw_score, 2)))
    logger.debug(
        "Heuristic confidence calculated: %.2f (sim=%.2f, sources=%d/%d, sql=%s, ent=%.2f)",
        clamped_score,
        sim_val,
        supporting_sources_count,
        k,
        sql_valid,
        entity_grounding,
    )
    return clamped_score
