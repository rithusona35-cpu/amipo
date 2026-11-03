"""Failure Triage and Diagnostic Utility (Section 15).

Analyzes evaluation results and test failures using the 9-category error taxonomy:
1. wrong_route: Router misclassified query type
2. retrieval_miss: Key document chunk was not retrieved in top-K
3. bad_chunking: Chunk boundary truncated or fragmented essential facts
4. sql_template_missing: Database question has no corresponding parameterized SQL template
5. slot_extraction_error: Entity extraction failed for student_id, course_code, or company
6. model_phrasing_error: Evidence was present but LLM phrased without expected keywords
7. citation_mismatch: Missing or invalid bracketed citation tag [record_id]
8. over_refusal: System falsely refused a valid, in-scope query
9. hallucination: Ungrounded fabricated claim or failure to refuse adversarial prompt

General fixes only (data, config, glossary, templates, thresholds, prompts, code).
NEVER hard-code answers or special-case question text.
"""

import argparse
from collections import Counter
import csv
import glob
import json
import logging
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.error_taxonomy import TAXONOMY_CATEGORIES, classify_failure_case

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("triage_failures")


def find_latest_eval_report() -> Optional[Path]:
    results_dir = PROJECT_ROOT / "evaluation" / "results"
    if not results_dir.exists():
        return None
    candidates = sorted(results_dir.glob("eval_report_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None


def triage_evaluation_report(report_path: Path) -> Dict[str, Any]:
    with open(report_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    test_cases_map: Dict[str, Dict[str, Any]] = {}
    tc_file = PROJECT_ROOT / "evaluation" / "test_cases.json"
    if tc_file.exists():
        with open(tc_file, "r", encoding="utf-8") as f:
            raw_cases = json.load(f)
            test_cases_map = {c["id"]: c for c in raw_cases if "id" in c}

    failures: List[Dict[str, Any]] = []
    category_counts = Counter()

    eval_items = data.get("cases", data.get("case_results", data.get("detailed_test_results", [])))
    if not eval_items:
        # Check for matching or latest manual_review_*.csv in the same directory
        csv_candidate = report_path.with_name(report_path.stem.replace("eval_report_", "manual_review_") + ".csv")
        if not csv_candidate.exists():
            csv_candidates = sorted(report_path.parent.glob("manual_review_*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
            if csv_candidates:
                csv_candidate = csv_candidates[0]
        if csv_candidate and csv_candidate.exists():
            with open(csv_candidate, "r", encoding="utf-8") as cf:
                reader = csv.DictReader(cf)
                for row in reader:
                    eval_items.append({
                        "id": row.get("id"),
                        "case_id": row.get("id"),
                        "question": row.get("question"),
                        "actual_query_type": row.get("actual_query_type"),
                        "expected_query_type": row.get("expected_query_type"),
                        "answer": row.get("answer", ""),
                        "passed": False,
                        "accuracy_passed": False,
                        "confidence": float(row.get("confidence", 0.0) or 0.0),
                        "review_reasons": [r.strip() for r in (row.get("review_reasons") or "").split("|") if r.strip()],
                    })
    for item in eval_items:
        passed = item.get("passed", item.get("accuracy_passed", False))
        if not passed:
            cid = item.get("case_id", item.get("id"))
            tc = test_cases_map.get(cid, {})
            cat, reasons = classify_failure_case(tc, item)
            category_counts[cat] += 1
            failures.append({
                "case_id": cid,
                "question": item.get("question") or tc.get("question", ""),
                "expected_route": tc.get("expected_query_type"),
                "actual_route": item.get("actual_query_type") or item.get("query_type"),
                "taxonomy_category": cat,
                "reasons": reasons,
                "answer_snippet": (item.get("answer") or "")[:100],
            })

    return {
        "report_file": str(report_path.relative_to(PROJECT_ROOT)),
        "total_evaluated": len(eval_items),
        "total_failures": len(failures),
        "category_breakdown": dict(category_counts),
        "failures": failures,
    }


def suggest_general_remediations(cat: str) -> str:
    suggestions = {
        "wrong_route": "Review config/router_examples.yaml, config/domain_glossary.yaml, or pattern weights in router.py.",
        "retrieval_miss": "Calibrate similarity_floor, adjust chunk_size/overlap, or review hybrid retrieval weights in settings.yaml.",
        "bad_chunking": "Check chunk boundary splitting in app/ingestion/chunker.py to prevent clause fragmentation.",
        "sql_template_missing": "Add generalized parameterized SQL template and mapper in app/database/query_templates.py.",
        "slot_extraction_error": "Extend entity alias dictionary in config/aliases.yaml or entity regex in app/core/router.py.",
        "model_phrasing_error": "Refine few-shot grounding instructions and formatting directives in app/llm/prompts.py.",
        "citation_mismatch": "Verify [record_id] format propagation in app/grounding/validator.py and composer logic.",
        "over_refusal": "Check abstention_threshold in settings.yaml or inspect router cutoff threshold.",
        "hallucination": "Verify evidence grounding threshold, validator check, and adversarial pattern rules.",
    }
    return suggestions.get(cat, "Analyze failure logs and inspect trace.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Triages QA System Failures using 9-point Error Taxonomy")
    parser.add_argument("--report", type=str, help="Path to specific evaluation report JSON")
    args = parser.parse_args()

    report_path = Path(args.report).resolve() if args.report else find_latest_eval_report()

    print("=" * 70)
    print("               QA SYSTEM FAILURE TRIAGE & DIAGNOSTICS")
    print("=" * 70)

    if not report_path or not report_path.exists():
        print("[INFO] No previous evaluation run report found in evaluation/results/.")
        print("       Run 'python evaluation/run_eval.py' to generate a benchmark evaluation run.")
        print("=" * 70)
        return 0

    triage = triage_evaluation_report(report_path)
    print(f"Evaluation Source : {triage['report_file']}")
    print(f"Total Evaluated   : {triage['total_evaluated']}")
    print(f"Total Failures    : {triage['total_failures']}")
    print("-" * 70)

    if triage["total_failures"] == 0:
        print("[SUCCESS] Zero failures detected! System achieved 100% pass rate.")
        print("=" * 70)
        return 0

    print("Taxonomy Failure Breakdown:")
    for cat, count in sorted(triage["category_breakdown"].items(), key=lambda x: x[1], reverse=True):
        print(f"  • {cat:<24} : {count:>3} cases  -> Remediation: {suggest_general_remediations(cat)}")

    print("-" * 70)
    print(f"Sample Failure Details (First {min(5, len(triage['failures']))}):")
    for f in triage["failures"][:5]:
        print(f"  [{f['case_id']}] ({f['taxonomy_category']}) Q: {f['question']}")
        print(f"      Reasons : {', '.join(f['reasons'])}")
        print(f"      Answer  : {f['answer_snippet']}...")

    print("=" * 70)
    print("  Remember: Fixes must be general (data, config, templates, thresholds, code).")
    print("            Never hard-code answers or special-case question text.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
