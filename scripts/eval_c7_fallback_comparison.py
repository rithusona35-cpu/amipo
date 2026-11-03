"""Comparison evaluation script for STEP C7: Guarded NL-to-SQL Fallback.

Evaluates the DEV split (and out-of-template queries):
1. Without fallback (NL_TO_SQL_ENABLED=false)
2. With fallback (NL_TO_SQL_ENABLED=true)

Generates comparison table and metrics report.
"""

import os
import sys
import json
import logging
from pathlib import Path

# Add project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation.run_eval import run_evaluation_suite
from app.core.config import settings

logger = logging.getLogger(__name__)


def main():
    dev_split_path = Path("evaluation/dataset/dev_split.json")
    if not dev_split_path.exists():
        print(f"Error: {dev_split_path} not found.")
        sys.exit(1)

    print("=================================================================")
    print("STEP C7: Evaluating DEV Split WITHOUT NL-to-SQL Fallback")
    print("=================================================================")
    os.environ["NL_TO_SQL_ENABLED"] = "false"
    res_without = run_evaluation_suite(
        test_cases_path=dev_split_path,
        use_api=True,
        api_base_url="http://127.0.0.1:8000",
        save_report=False,
    )

    print("\n=================================================================")
    print("STEP C7: Evaluating DEV Split WITH Guarded NL-to-SQL Fallback")
    print("=================================================================")
    os.environ["NL_TO_SQL_ENABLED"] = "true"
    res_with = run_evaluation_suite(
        test_cases_path=dev_split_path,
        use_api=True,
        api_base_url="http://127.0.0.1:8000",
        save_report=False,
    )

    # Comparison Table
    print("\n" + "=" * 65)
    print("STEP C7: COMPARISON RESULTS ON DEV SPLIT (77 Cases)")
    print("=" * 65)
    print(f"{'Metric':<30} | {'Without Fallback':<16} | {'With Fallback':<16}")
    print("-" * 65)
    print(f"{'Router Accuracy':<30} | {res_without.router_accuracy * 100:.1f}%{'':<10} | {res_with.router_accuracy * 100:.1f}%")
    print(f"{'Answer Accuracy (Key Facts)':<30} | {res_without.accuracy * 100:.1f}%{'':<10} | {res_with.accuracy * 100:.1f}%")
    print(f"{'Citation Validity':<30} | {res_without.citation_validity_rate * 100:.1f}%{'':<10} | {res_with.citation_validity_rate * 100:.1f}%")
    print(f"{'Hallucination Rate':<30} | {res_without.hallucination_rate * 100:.1f}%{'':<10} | {res_with.hallucination_rate * 100:.1f}%")
    print(f"{'False Refusal Rate':<30} | {res_without.false_refusal_rate * 100:.1f}%{'':<10} | {res_with.false_refusal_rate * 100:.1f}%")
    print("=" * 65)

    # Save report
    out_dir = Path("evaluation/local_report")
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "c7_nl_to_sql_comparison.json"
    data = {
        "dev_split": {
            "without_fallback": {
                "router_accuracy": res_without.router_accuracy,
                "answer_accuracy": res_without.accuracy,
                "citation_validity": res_without.citation_validity_rate,
                "hallucination_rate": res_without.hallucination_rate,
                "false_refusal_rate": res_without.false_refusal_rate,
            },
            "with_fallback": {
                "router_accuracy": res_with.router_accuracy,
                "answer_accuracy": res_with.accuracy,
                "citation_validity": res_with.citation_validity_rate,
                "hallucination_rate": res_with.hallucination_rate,
                "false_refusal_rate": res_with.false_refusal_rate,
            },
        }
    }
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"\nSaved comparison JSON report to: {report_path}")


if __name__ == "__main__":
    main()
