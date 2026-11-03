"""Error Taxonomy Analysis Tool (Step C6 Part B.5).

Implements the official 9-category failure taxonomy for the institutional QA benchmark:
1. wrong_route: Router misclassified query type
2. retrieval_miss: Key document chunk was not retrieved in top-K
3. bad_chunking: Chunk boundary truncated or fragmented essential facts
4. sql_template_missing: Database question has no corresponding parameterized SQL template
5. slot_extraction_error: Entity extraction failed for student_id, course_code, or company
6. model_phrasing_error: Evidence was present but LLM phrased without expected keywords
7. citation_mismatch: Missing or invalid bracketed citation tag [record_id]
8. over_refusal: System falsely refused a valid, in-scope query
9. hallucination: Ungrounded fabricated claim or failure to refuse adversarial prompt
"""

from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

TAXONOMY_CATEGORIES = [
    "wrong_route",
    "retrieval_miss",
    "bad_chunking",
    "sql_template_missing",
    "slot_extraction_error",
    "model_phrasing_error",
    "citation_mismatch",
    "over_refusal",
    "hallucination",
]


@dataclass
class FailureTrace:
    case_id: str
    category: str
    question: str
    error_class: str
    router_trace: Dict[str, Any]
    retrieved_chunks: List[str]
    validator_decision: Dict[str, Any]
    actual_answer: str
    expected_contains: List[str]
    reasons: List[str] = field(default_factory=list)


def classify_failure_case(
    test_case: Dict[str, Any],
    eval_result: Dict[str, Any],
) -> Tuple[str, List[str]]:
    """Determines the primary root cause failure class from the 9 taxonomy classes."""
    reasons = []
    actual_route = eval_result.get("actual_query_type")
    expected_route = test_case.get("expected_query_type")
    answer = eval_result.get("answer", "")
    sources = eval_result.get("sources", [])
    is_refusal = eval_result.get("is_refusal", False)
    is_hallucination = eval_result.get("hallucination", False)
    is_false_refusal = eval_result.get("false_refusal", False)
    citation_valid = eval_result.get("citation_valid", True)
    route_matched = eval_result.get("route_matched", True)
    answer_correct = eval_result.get("ans_correct", eval_result.get("answer_correct", True))

    # 1. Hallucination check
    if is_hallucination:
        reasons.append("Answer contains fabricated claims or violated anti-hallucination negation")
        return "hallucination", reasons

    # 2. Over-refusal check
    if is_false_refusal:
        reasons.append("Legitimate in-scope question was rejected with generic refusal or unnecessary clarification")
        return "over_refusal", reasons

    # 3. Wrong route check
    if not route_matched:
        reasons.append(f"Query routed to '{actual_route}', but expected '{expected_route}'")
        return "wrong_route", reasons

    # 4. Citation mismatch
    if expected_route in ("DOCUMENT_QUERY", "HYBRID_QUERY") and not citation_valid:
        reasons.append("Answer did not contain valid bracketed citation tag matching grounded source chunks")
        return "citation_mismatch", reasons

    # Database query specific analyses
    if expected_route in ("DATABASE_QUERY", "HYBRID_QUERY"):
        # Check if SQL template or placement engine failed
        low_ans = answer.lower()
        if "sql error" in low_ans or "not supported" in low_ans or "no matching template" in low_ans:
            reasons.append("No parameterized SQL template was matched for this database intent")
            return "sql_template_missing", reasons

        if "please specify" in low_ans or "please provide" in low_ans:
            reasons.append("Slot extraction could not resolve required entity (roll no, subject code, etc.)")
            return "slot_extraction_error", reasons

        # If expected fact is missing from DB output
        exp_contains = test_case.get("expected_answer_contains") or test_case.get("expected_contains") or []
        missing_facts = [fact for fact in exp_contains if fact.lower() not in answer.lower()]
        if missing_facts:
            reasons.append(f"Database answer omitted required facts: {missing_facts}")
            return "slot_extraction_error", reasons

    # Document / Policy query specific analyses
    if expected_route in ("DOCUMENT_QUERY", "HYBRID_QUERY"):
        # Check retrieval miss: were expected chunks retrieved?
        retrieved_ids = [str(s.get("record_id", s.get("source", ""))) if isinstance(s, dict) else str(s) for s in sources]
        expected_chunks = test_case.get("expected_source_record_ids") or test_case.get("expected_evidence_chunks") or []
        if expected_chunks and not any(ec in retrieved_ids for ec in expected_chunks):
            reasons.append(f"Ground-truth chunk(s) {expected_chunks} missing from top retrieved {retrieved_ids}")
            return "retrieval_miss", reasons

        # Check bad chunking: answer truncated or fragmented
        if any("..." in (s.get("snippet", "") if isinstance(s, dict) else "") for s in sources) and not answer_correct:
            reasons.append("Snippet boundary split the core sentence containing the required answer fact")
            return "bad_chunking", reasons

        # Model phrasing error: evidence was present but LLM formulated answer without key phrases
        exp_contains = test_case.get("expected_answer_contains") or test_case.get("expected_contains") or []
        missing_facts = [fact for fact in exp_contains if fact.lower() not in answer.lower()]
        if missing_facts:
            reasons.append(f"Evidence retrieved, but LLM missed key phrases: {missing_facts}")
            return "model_phrasing_error", reasons

    # Fallback to model phrasing error if unclassified failure
    reasons.append("Output deviated from expected evaluation assertions")
    return "model_phrasing_error", reasons


def analyze_evaluation_results(
    eval_cases_with_results: List[Tuple[Dict[str, Any], Dict[str, Any]]]
) -> Tuple[Dict[str, int], List[FailureTrace]]:
    """Analyzes all evaluated cases and builds taxonomy counts and worst traces."""
    counts: Counter = Counter({cat: 0 for cat in TAXONOMY_CATEGORIES})
    failure_traces: List[FailureTrace] = []

    for test_case, res in eval_cases_with_results:
        ans_correct = res.get("ans_correct", res.get("answer_correct", True))
        route_matched = res.get("route_matched", True)
        hallucination = res.get("hallucination", False)
        false_refusal = res.get("false_refusal", False)
        citation_valid = res.get("citation_valid", True)

        is_pass = (
            route_matched
            and ans_correct
            and not hallucination
            and not false_refusal
            and citation_valid
        )
        if not is_pass:
            err_class, reasons = classify_failure_case(test_case, res)
            counts[err_class] += 1

            # Extract router trace info
            router_trace = {
                "expected": test_case.get("expected_query_type"),
                "actual": res.get("actual_query_type"),
                "confidence": res.get("confidence", 0.0),
                "matched": route_matched,
            }

            # Extract retrieved chunks
            chunks = []
            for s in res.get("sources", []):
                if isinstance(s, dict):
                    chunks.append(f"[{s.get('record_id', s.get('source', ''))}] {s.get('snippet', '')[:80]}...")
                else:
                    chunks.append(f"[{s}]")

            # Validator decision
            validator_decision = {
                "citation_valid": res.get("citation_valid", True),
                "hallucination": res.get("hallucination", False),
                "false_refusal": res.get("false_refusal", False),
                "review_reasons": res.get("review_reasons", []),
            }

            trace = FailureTrace(
                case_id=test_case.get("id", "UNKNOWN"),
                category=test_case.get("category", "UNKNOWN"),
                question=test_case.get("question", ""),
                error_class=err_class,
                router_trace=router_trace,
                retrieved_chunks=chunks,
                validator_decision=validator_decision,
                actual_answer=res.get("answer", ""),
                expected_contains=test_case.get("expected_contains", []),
                reasons=reasons,
            )
            failure_traces.append(trace)

    return dict(counts), failure_traces


def print_taxonomy_report(counts: Dict[str, int], traces: List[FailureTrace], limit: int = 10) -> None:
    """Prints formatted error taxonomy table and deep inspection for worst cases."""
    total_failures = sum(counts.values())

    print("\n" + "=" * 70)
    print(" ERROR TAXONOMY ANALYSIS REPORT (9 Failure Classes)")
    print("=" * 70)
    print(f"Total Evaluated Failures: {total_failures}")
    print("-" * 70)
    print(f" {'Taxonomy Category':<28} | {'Failure Count':<14} | {'% of Failures':<14}")
    print("-" * 70)

    for cat in TAXONOMY_CATEGORIES:
        cnt = counts.get(cat, 0)
        pct = (cnt / total_failures * 100.0) if total_failures > 0 else 0.0
        print(f" {cat:<28} | {cnt:<14} | {pct:>6.1f}%")
    print("=" * 70)

    if not traces:
        print("\n--- Zero Failure Cases Detected! Clean Evaluation Run ---")
        return

    print(f"\n--- WORST {min(limit, len(traces))} DETAILED FAILURE TRACES ---")
    for idx, t in enumerate(traces[:limit], 1):
        print(f"\n[{idx}] Case {t.case_id} | Class: {t.error_class} | Category: {t.category}")
        print(f"    Question: {t.question}")
        print(f"    Router Trace: actual={t.router_trace['actual']} (expected={t.router_trace['expected']}, conf={t.router_trace['confidence']})")
        print(f"    Retrieved Chunks ({len(t.retrieved_chunks)}): {t.retrieved_chunks[:2]}")
        print(f"    Validator Decision: {t.validator_decision}")
        print(f"    Expected Contains: {t.expected_contains}")
        print(f"    Actual Answer: {t.actual_answer[:160]}...")
        print(f"    Root Cause: {'; '.join(t.reasons)}")
