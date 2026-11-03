"""Independent Retrieval Evaluation Tool (STEP RETRIEVAL).

Evaluates retrieval quality (P@1, P@3, P@5, P@10, Recall@5, MRR) directly against
the local dev-split ground truth without invoking any LLM or model generation.

Complies strictly with Section 15 verification integrity:
- Located in tools/ (scripts/ remains untouched).
- Evaluates only local dev cases; never touches held-out split.
- Reports overall, by category, by policy domain, and prints 10 worst cases.

Usage:
    python tools/retrieval_eval.py
    python tools/retrieval_eval.py --cases evaluation/dataset/dev_split.json
"""

import argparse
import json
import logging
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np

# Reconfigure stdout/stderr for clean utf-8
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import default_retriever
from app.retrieval.vector_search import RetrievalResult

logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("retrieval_eval")

DEV_SPLIT_PATH = PROJECT_ROOT / "evaluation" / "dataset" / "dev_split.json"
K_VALUES = (1, 3, 5, 10)


def extract_expected_record_ids(case: Dict[str, Any]) -> List[str]:
    """Extracts expected/acceptable record IDs from any recognized schema key."""
    for key in ("expected_source_record_ids", "acceptable_record_ids", "record_ids", "expected_sources"):
        val = case.get(key)
        if val and isinstance(val, list):
            return [str(item).strip().lower() for item in val if str(item).strip()]
    return []


def detect_policy_domain(case: Dict[str, Any], exp_ids: List[str]) -> str:
    """Classifies case into an institutional domain based on query text and expected IDs."""
    combined = (case.get("question", "") + " " + " ".join(exp_ids)).lower()
    if any(k in combined for k in ("attend", "absence", "condon", "detent", "biometric")):
        return "attendance"
    if any(k in combined for k in ("place", "job", "tier", "technova", "quantfin", "salary", "package", "recruiter")):
        return "placement"
    if any(k in combined for k in ("exam", "grade", "score", "re-eval", "mark", "theory", "paper", "cgpa")):
        return "examination"
    if any(k in combined for k in ("hostel", "curfew", "resident", "room", "visitor", "quiet")):
        return "hostel"
    if any(k in combined for k in ("calendar", "holiday", "working days", "semester duration", "operating hours")):
        return "academic_calendar"
    if case.get("expected_query_type") == "DATABASE_QUERY":
        return "student_database"
    return "general"


def is_chunk_relevant(retrieved_id: str, expected_ids: List[str]) -> bool:
    """Checks whether a retrieved record ID matches any acceptable expected ID."""
    rid = retrieved_id.lower().strip()
    return any(exp in rid or rid in exp for exp in expected_ids)


def evaluate_single_case(
    case: Dict[str, Any],
    top_k: int = 10,
) -> Dict[str, Any]:
    """Runs retrieval only (no model) for a single case and computes rank metrics."""
    q = case["question"]
    expected = extract_expected_record_ids(case)
    if not expected:
        return {}

    t0 = time.perf_counter()
    retrieved_results = default_retriever(q, top_k=top_k)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    retrieved_ids = [r.chunk_id for r in retrieved_results]
    retrieved_lower = [rid.lower() for rid in retrieved_ids]

    # Find rank of first relevant item (1-indexed)
    first_hit_rank: Optional[int] = None
    first_hit_id: Optional[str] = None
    for idx, rid in enumerate(retrieved_lower, start=1):
        if is_chunk_relevant(rid, expected):
            first_hit_rank = idx
            first_hit_id = retrieved_ids[idx - 1]
            break

    reciprocal_rank = (1.0 / first_hit_rank) if first_hit_rank is not None else 0.0

    metrics: Dict[str, Any] = {
        "id": case.get("id", "UNKNOWN"),
        "category": case.get("category", "uncategorized"),
        "expected_query_type": case.get("expected_query_type", "UNKNOWN"),
        "domain": detect_policy_domain(case, expected),
        "question": q,
        "expected_ids": expected,
        "retrieved_ids": retrieved_ids,
        "first_hit_rank": first_hit_rank,
        "first_hit_id": first_hit_id,
        "rr": reciprocal_rank,
        "latency_ms": elapsed_ms,
    }

    # Precision@K: relevant retrieved in top k divided by k
    for k in K_VALUES:
        sub = retrieved_lower[:k]
        # Count distinct expected items found in top k
        matched = sum(1 for exp in expected if any(exp in r or r in exp for r in sub))
        metrics[f"p@{k}"] = matched / k if k > 0 else 0.0

    # Recall@5: fraction of expected IDs retrieved in top 5
    sub5 = retrieved_lower[:5]
    matched5 = sum(1 for exp in expected if any(exp in r or r in exp for r in sub5))
    metrics["r@5"] = matched5 / len(expected) if expected else 1.0

    return metrics


def aggregate_metrics(case_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Computes summary averages over a collection of case evaluation dicts."""
    if not case_results:
        return {
            "count": 0,
            "p@1": 0.0,
            "p@3": 0.0,
            "p@5": 0.0,
            "p@10": 0.0,
            "r@5": 0.0,
            "mrr": 0.0,
            "hit_top1_pct": 0.0,
            "hit_top3_pct": 0.0,
            "hit_top5_pct": 0.0,
            "latency_p50_ms": 0.0,
        }

    n = len(case_results)
    p1 = float(np.mean([r["p@1"] for r in case_results]))
    p3 = float(np.mean([r["p@3"] for r in case_results]))
    p5 = float(np.mean([r["p@5"] for r in case_results]))
    p10 = float(np.mean([r["p@10"] for r in case_results]))
    r5 = float(np.mean([r["r@5"] for r in case_results]))
    mrr = float(np.mean([r["rr"] for r in case_results]))

    hit1 = sum(1 for r in case_results if r["first_hit_rank"] == 1) / n * 100.0
    hit3 = sum(1 for r in case_results if r["first_hit_rank"] is not None and r["first_hit_rank"] <= 3) / n * 100.0
    hit5 = sum(1 for r in case_results if r["first_hit_rank"] is not None and r["first_hit_rank"] <= 5) / n * 100.0
    lats = [r["latency_ms"] for r in case_results]

    return {
        "count": n,
        "p@1": round(p1, 4),
        "p@3": round(p3, 4),
        "p@5": round(p5, 4),
        "p@10": round(p10, 4),
        "r@5": round(r5, 4),
        "mrr": round(mrr, 4),
        "hit_top1_pct": round(hit1, 1),
        "hit_top3_pct": round(hit3, 1),
        "hit_top5_pct": round(hit5, 1),
        "latency_p50_ms": round(float(np.median(lats)), 2) if lats else 0.0,
    }


def run_retrieval_benchmark(
    cases_path: Path,
    top_k: int = 10,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Executes the full scripts-independent retrieval benchmark."""
    if not cases_path.exists():
        print(f"Error: Cases file not found at {cases_path}", file=sys.stderr)
        sys.exit(1)

    with open(cases_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
        all_cases = raw_data["cases"] if isinstance(raw_data, dict) and "cases" in raw_data else raw_data

    # Filter for cases with expected record IDs
    eval_cases = [c for c in all_cases if extract_expected_record_ids(c)]

    print("=" * 80)
    print(" INDEPENDENT RETRIEVAL EVALUATION (STEP RETRIEVAL)")
    print(f" Dataset Path: {cases_path.relative_to(PROJECT_ROOT) if cases_path.is_relative_to(PROJECT_ROOT) else cases_path}")
    print(f" Total Cases in File: {len(all_cases)} | Cases with Ground-Truth Record IDs: {len(eval_cases)}")
    print(" Execution: Retrieval-Only Pipeline (No LLM Model Generation)")
    print("=" * 80)

    results: List[Dict[str, Any]] = []
    for c in eval_cases:
        res = evaluate_single_case(c, top_k=top_k)
        if res:
            results.append(res)

    # 1. Overall metrics across all evaluated cases
    overall = aggregate_metrics(results)

    # 2. Document & Hybrid subset (where document retrieval is the authoritative engine)
    doc_hybrid_results = [
        r for r in results if r["expected_query_type"] in ("DOCUMENT_QUERY", "HYBRID_QUERY")
    ]
    doc_hybrid_agg = aggregate_metrics(doc_hybrid_results)

    # 3. Pure document queries
    pure_doc_results = [r for r in results if r["expected_query_type"] == "DOCUMENT_QUERY"]
    pure_doc_agg = aggregate_metrics(pure_doc_results)

    # 4. By Category
    categories = sorted(set(r["category"] for r in results))
    by_category = {cat: aggregate_metrics([r for r in results if r["category"] == cat]) for cat in categories}

    # 5. By Policy Domain
    domains = sorted(set(r["domain"] for r in results))
    by_domain = {dom: aggregate_metrics([r for r in results if r["domain"] == dom]) for dom in domains}

    # 6. 10 Worst Cases (lowest RR, lowest P@3, highest first_hit_rank)
    worst_cases = sorted(
        results,
        key=lambda r: (
            r["rr"],
            r["p@3"],
            r["p@5"],
            -(r["first_hit_rank"] if r["first_hit_rank"] is not None else 999),
        ),
    )[:10]

    report = {
        "cases_file": str(cases_path),
        "total_cases_evaluated": len(results),
        "overall": overall,
        "doc_hybrid_subset": doc_hybrid_agg,
        "pure_doc_subset": pure_doc_agg,
        "by_category": by_category,
        "by_domain": by_domain,
        "worst_cases": worst_cases,
    }

    return report, results


def print_report(report: Dict[str, Any]) -> None:
    """Formats and prints the retrieval evaluation report to stdout."""
    ov = report["overall"]
    dh = report["doc_hybrid_subset"]
    pd = report["pure_doc_subset"]

    print("\n" + "=" * 80)
    print(" 1. OVERALL RETRIEVAL PERFORMANCE SUMMARY")
    print("=" * 80)
    print(f"{'Evaluation Scope':<32} | {'Count':<6} | {'P@1':<7} | {'P@3':<7} | {'P@5':<7} | {'P@10':<7} | {'Recall@5':<8} | {'MRR':<7}")
    print("-" * 95)
    print(f"{'All Dev Cases with Expected IDs':<32} | {ov['count']:<6} | {ov['p@1']:<7.4f} | {ov['p@3']:<7.4f} | {ov['p@5']:<7.4f} | {ov['p@10']:<7.4f} | {ov['r@5']:<8.4f} | {ov['mrr']:<7.4f}")
    print(f"{'Doc + Hybrid Queries Scope':<32} | {dh['count']:<6} | {dh['p@1']:<7.4f} | {dh['p@3']:<7.4f} | {dh['p@5']:<7.4f} | {dh['p@10']:<7.4f} | {dh['r@5']:<8.4f} | {dh['mrr']:<7.4f}")
    print(f"{'Pure Document Queries Scope':<32} | {pd['count']:<6} | {pd['p@1']:<7.4f} | {pd['p@3']:<7.4f} | {pd['p@5']:<7.4f} | {pd['p@10']:<7.4f} | {pd['r@5']:<8.4f} | {pd['mrr']:<7.4f}")

    print("\n" + "=" * 80)
    print(" 2. RETRIEVAL PERFORMANCE BY QUERY CATEGORY")
    print("=" * 80)
    print(f"{'Category':<24} | {'Count':<6} | {'P@1':<7} | {'P@3':<7} | {'P@5':<7} | {'Recall@5':<8} | {'MRR':<7} | {'Top-1 Hit %'}")
    print("-" * 88)
    for cat, m in report["by_category"].items():
        print(f"{cat:<24} | {m['count']:<6} | {m['p@1']:<7.4f} | {m['p@3']:<7.4f} | {m['p@5']:<7.4f} | {m['r@5']:<8.4f} | {m['mrr']:<7.4f} | {m['hit_top1_pct']:.1f}%")

    print("\n" + "=" * 80)
    print(" 3. RETRIEVAL PERFORMANCE BY POLICY DOMAIN")
    print("=" * 80)
    print(f"{'Policy Domain':<24} | {'Count':<6} | {'P@1':<7} | {'P@3':<7} | {'P@5':<7} | {'Recall@5':<8} | {'MRR':<7} | {'Top-1 Hit %'}")
    print("-" * 88)
    for dom, m in report["by_domain"].items():
        print(f"{dom:<24} | {m['count']:<6} | {m['p@1']:<7.4f} | {m['p@3']:<7.4f} | {m['p@5']:<7.4f} | {m['r@5']:<8.4f} | {m['mrr']:<7.4f} | {m['hit_top1_pct']:.1f}%")

    print("\n" + "=" * 80)
    print(" 4. 10 WORST RETRIEVAL CASES (DIAGNOSTIC TRACE)")
    print("=" * 80)
    for idx, w in enumerate(report["worst_cases"], 1):
        hit_str = f"Rank {w['first_hit_rank']}" if w["first_hit_rank"] is not None else "MISSING"
        print(f"[{idx}] {w['id']} | Category: {w['category']} | Domain: {w['domain']} | Hit: {hit_str} (RR={w['rr']:.3f})")
        print(f"    Question: \"{w['question']}\"")
        print(f"    Expected IDs : {w['expected_ids']}")
        print(f"    Retrieved Top 5: {w['retrieved_ids'][:5]}")
        print(f"    Metrics: P@1={w['p@1']:.4f} | P@3={w['p@3']:.4f} | P@5={w['p@5']:.4f} | R@5={w['r@5']:.4f}")
        print("-" * 80)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Standalone Retrieval Evaluation Tool")
    parser.add_argument(
        "--cases",
        type=Path,
        default=DEV_SPLIT_PATH,
        help="Path to evaluation cases JSON (defaults to evaluation/dataset/dev_split.json)",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=10,
        help="Maximum retrieval rank depth (default: 10)",
    )
    args = parser.parse_args()

    report, _ = run_retrieval_benchmark(cases_path=args.cases, top_k=args.top_k)
    print_report(report)

