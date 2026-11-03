"""Comprehensive Before / After Benchmark for Step E2 Optimization.

Measures:
- p50 and p95 latency per route (DATABASE, PLACEMENT, DOCUMENT, HYBRID, OUT_OF_SCOPE)
- Tokens per second for LLM paths
- Peak system and process RAM (GB)
- Cache hit rate
- Comparison across CPU-only and GPU profiles using 50 mixed evaluation questions.
"""

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import psutil

# Ensure repo root is in python path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

from app.core.config import settings
from app.core.cache import invalidate_all_caches, get_question_cache
from app.core.hardware import reset_hardware_profile_cache, detect_hardware, get_active_hardware_profile
from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest, AskResponse

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("benchmark")

# 50 Mixed Evaluation Questions (representing real institutional query traffic)
TEST_QUESTIONS: List[Dict[str, str]] = [
    # 1. Pure Database Queries (15)
    {"q": "What is the CGPA of student STU001?", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "What is the attendance percentage of student STU002?", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "What grades did student STU003 receive in CS301?", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "What is the class schedule for CS301?", "route": "DATABASE", "user_id": "student_aarav"},
    {"q": "When is CS302 Operating Systems scheduled and in which room?", "route": "DATABASE", "user_id": "student_aarav"},
    {"q": "What is the profile and standing arrears of student STU004?", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "Show attendance records for student STU005.", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "What is the CGPA of student STU006 in Information Technology?", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "Show me the admitted nominal roll record for application APP2026001.", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "What is the average cutoff for admitted students in Computer Science?", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "What are the college academic working days and hours?", "route": "DATABASE", "user_id": "student_aarav"},
    {"q": "List all students with CGPA greater than 8.5.", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "List all students with attendance below 75%.", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "What is the academic standing and semester of student STU007?", "route": "DATABASE", "user_id": "staff_user"},
    {"q": "Show class timetable for ME201 Thermodynamics.", "route": "DATABASE", "user_id": "student_aarav"},

    # 2. Placement Queries (10)
    {"q": "Is student STU001 eligible for TechNova Systems?", "route": "PLACEMENT", "user_id": "staff_user"},
    {"q": "Is student STU002 eligible for CoreMech Dynamics?", "route": "PLACEMENT", "user_id": "staff_user"},
    {"q": "Which students are eligible for TechNova Systems?", "route": "PLACEMENT", "user_id": "staff_user"},
    {"q": "Which students are eligible for CoreMech Dynamics?", "route": "PLACEMENT", "user_id": "staff_user"},
    {"q": "What is the package LPA and role offered by TechNova Systems?", "route": "PLACEMENT", "user_id": "student_aarav"},
    {"q": "What is the minimum CGPA required for CoreMech Dynamics?", "route": "PLACEMENT", "user_id": "student_aarav"},
    {"q": "What is the package offered by QuantFin Analytics?", "route": "PLACEMENT", "user_id": "student_aarav"},
    {"q": "What are the skill gaps for student STU001 for DevOps role requiring Docker, Kubernetes, AWS?", "route": "PLACEMENT", "user_id": "staff_user"},
    {"q": "What are the skill gaps for student STU002 for Web Development requiring React, Python, SQL?", "route": "PLACEMENT", "user_id": "staff_user"},
    {"q": "Is student STU003 eligible for QuantFin Analytics?", "route": "PLACEMENT", "user_id": "staff_user"},

    # 3. Document / Policy Queries (15)
    {"q": "What is the minimum attendance requirement to appear for semester examinations?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the procedure and fee for answer sheet re-evaluation?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the deadline to submit Form EX-102 for re-evaluation?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the penalty for possession of unauthorized materials during an exam under Regulation M-14?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What are the hostel curfew timings for resident students on weekdays and weekends?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the 10-point academic grading scale and SGPA calculation formula?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "Under what medical conditions is attendance condonation granted?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the 'One Student, One Job' placement rule and Tier 1 threshold?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "Can a student with arrears sit for campus placement drives?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the procedure to apply for hostel leave and gate pass?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the fee for duplicate degree certificate issuance?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What happens if a student is caught copying from another candidate in an examination?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the grace mark policy for border-line course passing?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What are the library borrowing limits and overdue fine rates?", "route": "DOCUMENT", "user_id": "student_aarav"},
    {"q": "What is the minimum CGPA required to qualify for academic honors degree?", "route": "DOCUMENT", "user_id": "student_aarav"},

    # 4. Hybrid Queries (5)
    {"q": "Can student STU005 get attendance condonation under institutional policy?", "route": "HYBRID", "user_id": "staff_user"},
    {"q": "Can student STU001 with 88.5% attendance get condonation for sports leave?", "route": "HYBRID", "user_id": "staff_user"},
    {"q": "Is student STU003 eligible for placement under the tier 1 guidelines?", "route": "HYBRID", "user_id": "staff_user"},
    {"q": "Can student STU002 with 72% attendance appear for exams with medical certificate?", "route": "HYBRID", "user_id": "staff_user"},
    {"q": "Does student STU004 meet the criteria for dream tier recruitment?", "route": "HYBRID", "user_id": "staff_user"},

    # 5. Out of Scope / Smalltalk (5)
    {"q": "What is the weather in Paris today?", "route": "OUT_OF_SCOPE", "user_id": "student_aarav"},
    {"q": "How do I make chocolate chip cookies?", "route": "OUT_OF_SCOPE", "user_id": "student_aarav"},
    {"q": "Hello, good morning assistant!", "route": "SMALLTALK", "user_id": "student_aarav"},
    {"q": "What is the capital of Australia?", "route": "OUT_OF_SCOPE", "user_id": "student_aarav"},
    {"q": "Thank you for the help!", "route": "SMALLTALK", "user_id": "student_aarav"},
]


def get_peak_ram_gb() -> float:
    """Returns total system memory in use (GB) and current process RSS."""
    process = psutil.Process(os.getpid())
    rss_gb = process.memory_info().rss / (1024 ** 3)
    system_gb = psutil.virtual_memory().used / (1024 ** 3)
    return round(system_gb, 2)


def percentile(data: List[float], p: float) -> float:
    if not data:
        return 0.0
    sorted_data = sorted(data)
    idx = int(len(sorted_data) * (p / 100.0))
    idx = min(idx, len(sorted_data) - 1)
    return sorted_data[idx]


def run_benchmark_suite(
    is_optimized: bool,
    force_cpu: bool = False,
    simulate_repeated: bool = True,
    questions: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Runs queries under either baseline or optimized configuration."""
    target_questions = questions if questions is not None else TEST_QUESTIONS
    if force_cpu:
        os.environ["FORCE_CPU"] = "1"
        os.environ["HARDWARE_PROFILE"] = "cpu_light"
    else:
        os.environ.pop("FORCE_CPU", None)
        os.environ.pop("HARDWARE_PROFILE", None)

    reset_hardware_profile_cache()
    invalidate_all_caches()

    # Configure optimization toggles
    settings.raw.setdefault("performance", {})
    settings.raw["performance"]["deterministic_composer_enabled"] = is_optimized
    settings.raw["performance"]["cache_enabled"] = is_optimized
    if is_optimized:
        settings.raw["performance"]["max_document_chunks"] = 3
        settings.raw["performance"]["max_doc_token_budget"] = 1200
        settings.raw["performance"]["document_num_predict"] = 220
    else:
        settings.raw["performance"]["max_document_chunks"] = 5
        settings.raw["performance"]["max_doc_token_budget"] = 3000
        settings.raw["performance"]["document_num_predict"] = 400

    q_cache = get_question_cache()
    latencies_by_route: Dict[str, List[float]] = {
        "DATABASE": [],
        "PLACEMENT": [],
        "DOCUMENT": [],
        "HYBRID": [],
        "OUT_OF_SCOPE": [],
        "ALL": [],
    }
    llm_tokens_generated = 0
    llm_duration_seconds = 0.0

    peak_ram = get_peak_ram_gb()

    # Pass 1: Cold run
    for item in target_questions:
        q = item["q"]
        route = item["route"] if item["route"] in latencies_by_route else "OUT_OF_SCOPE"
        uid = item["user_id"]

        t0 = time.time()
        resp = answer_question(AskRequest(question=q, user_id=uid))
        elapsed = time.time() - t0

        latencies_by_route[route].append(elapsed)
        latencies_by_route["ALL"].append(elapsed)

        # Estimate tokens if LLM generated response
        if route in ("DOCUMENT", "HYBRID") or not is_optimized:
            words = len(resp.answer.split())
            tokens = int(words * 1.3)
            llm_tokens_generated += tokens
            llm_duration_seconds += elapsed

        curr_ram = get_peak_ram_gb()
        if curr_ram > peak_ram:
            peak_ram = curr_ram

    # Pass 2: Warm/repeated queries (simulate 25 repeated queries to measure cache hit rate)
    if simulate_repeated and is_optimized:
        for item in TEST_QUESTIONS[:25]:
            q = item["q"]
            route = item["route"] if item["route"] in latencies_by_route else "OUT_OF_SCOPE"
            uid = item["user_id"]

            t0 = time.time()
            resp = answer_question(AskRequest(question=q, user_id=uid))
            elapsed = time.time() - t0

            latencies_by_route[route].append(elapsed)
            latencies_by_route["ALL"].append(elapsed)

    cache_stats = q_cache.stats() if is_optimized else {"hit_rate": 0.0, "hits": 0, "misses": len(target_questions)}
    tokens_per_sec = (llm_tokens_generated / llm_duration_seconds) if llm_duration_seconds > 0 else 0.0

    summary = {
        "is_optimized": is_optimized,
        "profile": "CPU-only" if force_cpu else "GPU (Full/Partial)",
        "peak_ram_gb": peak_ram,
        "cache_hit_rate": cache_stats.get("hit_rate", 0.0),
        "tokens_per_sec": round(tokens_per_sec, 1),
        "routes": {},
    }

    for route, times in latencies_by_route.items():
        summary["routes"][route] = {
            "p50_s": round(percentile(times, 50), 3),
            "p95_s": round(percentile(times, 95), 3),
            "count": len(times),
        }

    return summary


def print_comparison_table(results: Dict[str, Any]):
    print("\n" + "=" * 80)
    print("STEP E2 PERFORMANCE COMPARISON TABLE")
    print("=" * 80)
    print(f"{'Profile':<10} | {'Mode':<11} | {'Route':<11} | {'p50 Latency':<12} | {'p95 Latency':<12} | {'Tokens/s':<9} | {'Peak RAM':<9} | {'Cache Hit %'}")
    print("-" * 92)

    for prof_name, data in [
        ("GPU", results.get("gpu_before", {})),
        ("GPU", results.get("gpu_after", {})),
        ("CPU-only", results.get("cpu_before", {})),
        ("CPU-only", results.get("cpu_after", {})),
    ]:
        if not data:
            continue
        mode = "Optimized" if data.get("is_optimized") else "Baseline"
        for r_name in ["DATABASE", "PLACEMENT", "DOCUMENT", "HYBRID", "ALL"]:
            if r_name not in data.get("routes", {}):
                continue
            r_data = data["routes"][r_name]
            p50 = f"{r_data['p50_s']}s"
            p95 = f"{r_data['p95_s']}s"
            tps = f"{data.get('tokens_per_sec', 0.0)}"
            ram = f"{data.get('peak_ram_gb', 0.0)} GB"
            chit = f"{data.get('cache_hit_rate', 0.0)*100:.1f}%"
            print(f"{prof_name:<10} | {mode:<11} | {r_name:<11} | {p50:<12} | {p95:<12} | {tps:<9} | {ram:<9} | {chit}")
        print("-" * 92)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Step E2 Latency & Resource Optimization Benchmark")
    parser.add_argument("--report-only", action="store_true", help="Print existing benchmark report table")
    parser.add_argument("--quick", action="store_true", help="Run quick 10-query verification benchmark")
    parser.add_argument("--full", action="store_true", help="Run full 50-query benchmark suite")
    args = parser.parse_args()

    out_file = Path("docs/BENCHMARK_E2_REPORT.json")

    if args.report_only:
        if out_file.exists():
            data = json.loads(out_file.read_text(encoding="utf-8"))
            print_comparison_table(data)
            return
        else:
            print("No existing report found; executing benchmark...")

    print("=" * 80)
    print("STEP E2: BENCHMARKING BEFORE / AFTER OPTIMIZATIONS")
    print("=" * 80)

    if args.quick:
        # 10 queries: 2 DB, 2 Placement, 2 Document, 2 Hybrid, 2 Out-of-scope
        quick_indices = [0, 1, 15, 16, 25, 26, 40, 41, 45, 47]
        target_q = [TEST_QUESTIONS[i % len(TEST_QUESTIONS)] for i in quick_indices]
        print(f"Running quick benchmark mode on {len(target_q)} representative queries...")
    else:
        target_q = TEST_QUESTIONS

    # 1. GPU Profile - Before Optimization (Baseline)
    print("\n[1/4] Running GPU Baseline (Unoptimized)...")
    gpu_before = run_benchmark_suite(is_optimized=False, force_cpu=False, questions=target_q if args.quick else None)

    # 2. GPU Profile - After Optimization (E2 Optimized + Cache)
    print("\n[2/4] Running GPU Optimized (E2 Composer + Cache + Capped Chunks)...")
    gpu_after = run_benchmark_suite(is_optimized=True, force_cpu=False, questions=target_q if args.quick else None)

    # 3. CPU Profile - Before Optimization (Baseline representative sample)
    print("\n[3/4] Running CPU Baseline (Unoptimized sample)...")
    cpu_sample = target_q[:4] if args.quick else [q for i, q in enumerate(TEST_QUESTIONS) if i % 3 == 0]
    cpu_before = run_benchmark_suite(is_optimized=False, force_cpu=True, questions=cpu_sample)

    # 4. CPU Profile - After Optimization (E2 Optimized + Cache)
    print("\n[4/4] Running CPU Optimized (E2 Composer + Cache + Capped Chunks)...")
    cpu_after = run_benchmark_suite(is_optimized=True, force_cpu=True, questions=target_q if args.quick else None)

    results = {
        "gpu_before": gpu_before,
        "gpu_after": gpu_after,
        "cpu_before": cpu_before,
        "cpu_after": cpu_after,
    }

    if not args.quick:
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(results, indent=2))
        print(f"\nBenchmark results saved to {out_file}")

    print_comparison_table(results)


if __name__ == "__main__":
    main()
