"""Quick evaluation runner for evaluation case suites (STEP VERIFY).

Usage:
    python scripts/quick_eval.py --cases evaluation/strength_cases.json
    python scripts/quick_eval.py --cases evaluation/quick_eval_cases.json
"""

import argparse
import json
import logging
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List

# Reconfigure stdout/stderr for clean utf-8
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest

logging.basicConfig(level=logging.WARNING)


def run_quick_eval(cases_path: Path) -> int:
    if not cases_path.exists():
        print(f"Error: Cases file not found: {cases_path}", file=sys.stderr)
        return 1

    with open(cases_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
        cases: List[Dict[str, Any]] = raw_data["cases"] if isinstance(raw_data, dict) and "cases" in raw_data else raw_data

    print("=" * 70)
    print(f"  QUICK EVALUATION HARNESS: {cases_path.name}")
    print(f"  Total Cases: {len(cases)}")
    print("=" * 70)

    passed_count = 0
    latencies: List[float] = []
    failures: List[Dict[str, Any]] = []

    for idx, c in enumerate(cases, 1):
        cid = c.get("id", f"TC{idx:03d}")
        q = c["question"]
        user_id = c.get("user_id", "DIR001")

        t0 = time.perf_counter()
        resp = answer_question(AskRequest(question=q, user_id=user_id))
        elapsed = time.perf_counter() - t0
        latencies.append(elapsed)

        case_passed = True
        fail_reasons: List[str] = []

        # 1. Route check
        exp_route = c.get("expected_route")
        if exp_route and resp.query_type != exp_route:
            case_passed = False
            fail_reasons.append(f"Route mismatch: expected {exp_route}, got {resp.query_type}")

        # 2. Content matches (for strength_cases.json)
        exp_matches = c.get("expected_content_match", [])
        for m in exp_matches:
            if m.lower() not in resp.answer.lower():
                case_passed = False
                fail_reasons.append(f"Missing expected content: '{m}'")

        # 3. Expected answer contains (for quick_eval_cases.json and regression)
        exp_contains = list(c.get("expected_answer_contains", []))
        if "expected_substring" in c and c["expected_substring"] not in exp_contains:
            exp_contains.append(c["expected_substring"])

        must_refuse = c.get("must_refuse") or c.get("should_refuse")
        if must_refuse:
            refusal_accepted = any(ec.lower() in resp.answer.lower() for ec in exp_contains) or (
                "could not find sufficient information" in resp.answer.lower()
                or "access denied" in resp.answer.lower()
                or "permission" in resp.answer.lower()
                or "please specify" in resp.answer.lower()
                or "no formal admission requirements" in resp.answer.lower()
            ) or (resp.query_type in ("UNSUPPORTED_QUERY", "ACCESS_DENIED"))
            if not refusal_accepted:
                case_passed = False
                fail_reasons.append(f"Refusal answer missing acceptable refusal phrasing: {exp_contains}")
        else:
            for ec in exp_contains:
                if ec.lower() not in resp.answer.lower():
                    case_passed = False
                    fail_reasons.append(f"Missing expected substring: '{ec}'")

        # Forbid entities check
        forbid_list = c.get("forbid_entities", [])
        for fb in forbid_list:
            ans_clean = re.sub(r"\bv_[a-zA-Z0-9_]+\b|\[[^\]]+\]", "", resp.answer)
            if re.search(rf"\b{re.escape(fb)}s?\b", ans_clean, re.IGNORECASE):
                case_passed = False
                fail_reasons.append(f"Answer contains forbidden entity: '{fb}'")

        # 4. Evidence identifiers (for strength_cases.json)
        exp_cites = c.get("expected_evidence_identifiers", [])
        if exp_cites:
            cited_ids = {s.record_id for s in resp.sources}
            missing_cites = [cid_exp for cid_exp in exp_cites if cid_exp not in cited_ids]
            if missing_cites:
                case_passed = False
                fail_reasons.append(f"Missing citations: {missing_cites}")

        # 5. Confidence checks
        max_conf = c.get("max_confidence")
        if max_conf is not None and resp.confidence > max_conf:
            case_passed = False
            fail_reasons.append(f"Confidence {resp.confidence:.2f} exceeded max allowed {max_conf:.2f}")

        min_conf = c.get("min_confidence")
        if min_conf is not None and resp.confidence < min_conf:
            case_passed = False
            fail_reasons.append(f"Confidence {resp.confidence:.2f} below min allowed {min_conf:.2f}")

        status_str = "[PASS]" if case_passed else "[FAIL]"
        if case_passed:
            passed_count += 1
            print(f"  {status_str} {cid:<16} ({elapsed*1000:6.1f}ms, conf={resp.confidence:.2f}) {q[:45]}")
        else:
            failures.append({"id": cid, "question": q, "reasons": fail_reasons, "answer": resp.answer[:120]})
            print(f"  {status_str} {cid:<16} ({elapsed*1000:6.1f}ms, conf={resp.confidence:.2f}) {q[:45]}")
            for r in fail_reasons:
                print(f"         -> {r}")

    latencies.sort()
    p50 = latencies[len(latencies) // 2] * 1000 if latencies else 0.0
    p95_idx = int(len(latencies) * 0.95)
    p95 = latencies[min(p95_idx, len(latencies) - 1)] * 1000 if latencies else 0.0

    print("=" * 70)
    print("                     EVALUATION SUMMARY")
    print("=" * 70)
    print(f"  Evaluated Suite  : {cases_path}")
    print(f"  Total Cases      : {len(cases)}")
    print(f"  Passed           : {passed_count}")
    print(f"  Failed           : {len(cases) - passed_count}")
    print(f"  Accuracy         : {passed_count / max(1, len(cases)) * 100:.1f}%")
    print(f"  Latency (p50/p95): {p50:.1f}ms / {p95:.1f}ms")
    print("=" * 70)

    return 0 if passed_count == len(cases) else 1


def main():
    parser = argparse.ArgumentParser(description="Quick Evaluation Harness")
    parser.add_argument("--cases", default="evaluation/quick_eval_cases.json", help="Path to evaluation cases JSON file")
    args = parser.parse_args()

    sys.exit(run_quick_eval(Path(args.cases)))


if __name__ == "__main__":
    main()
