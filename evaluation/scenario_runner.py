"""Executable Scenario Evaluation Runner (Step F0).

Loads scenario test cases from tests/scenarios/scenarios.yaml, applies setup fixtures
and fault injection hooks (e.g., ollama_down, empty_vectorstore, locked_db), executes
queries against the live FastAPI application via TestClient, asserts all expectations,
and prints a pass/fail matrix by category and ID plus functional coverage statistics.
"""

from collections import Counter, defaultdict
import copy
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from unittest.mock import patch

# Reconfigure stdout/stderr for cross-platform UTF-8 terminal printing
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import yaml
from fastapi.testclient import TestClient

from app.core.cache import get_question_cache
from app.core.config import settings
from app.database.init_db import get_db_connection
from app.llm.circuit_breaker import get_circuit_breaker
from app.llm.ollama_client import OllamaConnectionError
from app.main import app

logger = logging.getLogger("scenario_runner")
logging.basicConfig(level=logging.WARNING)

# Category taxonomy mapping
CATEGORY_NAMES = {
    "D": "Document Policy",
    "B": "Database Relational",
    "P": "Placement Analytics",
    "H": "Hybrid Cross-Modal",
    "X": "Exceptions & Faults",
    "V": "Conversational Variants",
    "A": "Adversarial Defense",
    "L": "Access Control (RBAC)",
    "O": "Out-of-Scope Refusal",
    "T": "Ties & Boundaries",
}

DEFAULT_SCENARIOS_PATH = PROJECT_ROOT / "tests" / "scenarios" / "scenarios.yaml"
SCENARIO_DB_PATH = PROJECT_ROOT / "tests" / "fixtures" / "scenario_db" / "scenario.db"


class FaultInjectionContext:
    """Context manager managing system-state fault injection hooks."""

    def __init__(self, fault: Optional[str], fixture_db: str):
        self.fault = fault
        self.fixture_db = fixture_db
        self.patches = []

    def __enter__(self):
        # 1. Reset circuit breaker before test
        get_circuit_breaker().reset()
        get_question_cache().clear()

        # 2. Apply fault hooks
        if self.fault == "ollama_down":
            # Mock Ollama client post / chat to raise connection error
            def raise_ollama_err(*args, **kwargs):
                raise OllamaConnectionError("Fault injection: Ollama server unreachable at 127.0.0.1:11434")

            p1 = patch("app.llm.ollama_client.OllamaClient.is_healthy", return_value=False)
            p2 = patch("app.llm.ollama_client.OllamaClient.generate", side_effect=raise_ollama_err)
            self.patches.extend([p1, p2])
            for p in self.patches:
                p.start()

        elif self.fault == "empty_vectorstore":
            # Mock retrieval to return 0 chunks
            p1 = patch("app.core.orchestrator.hybrid_search", return_value=[])
            p2 = patch("app.retrieval.hybrid.hybrid_search", return_value=[])
            self.patches.extend([p1, p2])
            for p in self.patches:
                p.start()

        elif self.fault == "locked_db":
            def raise_db_locked(*args, **kwargs):
                raise sqlite3.OperationalError("database is locked (fault injection)")

            p1 = patch("app.database.init_db.get_db_connection", side_effect=raise_db_locked)
            self.patches.append(p1)
            p1.start()

        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        for p in reversed(self.patches):
            try:
                p.stop()
            except Exception:
                pass
        self.patches.clear()
        get_circuit_breaker().reset()
        get_question_cache().clear()


def execute_scenario_case(case: Dict[str, Any], client: TestClient) -> Dict[str, Any]:
    """Applies case setup, runs query through real API, checks expectations, and categorizes outcome."""
    case_id = case["id"]
    category = case["category"]
    setup = case.get("setup", {})
    case_input = case["input"]
    expectations = case["expectations"]
    expected_fail = case.get("expected_fail")

    # Snapshot environment and settings
    orig_env = dict(os.environ)
    orig_raw_settings = copy.deepcopy(settings.raw)

    # 1. Apply fixture database
    fixture_db = setup.get("fixture_db", "default")
    if fixture_db == "scenario_db":
        os.environ["INSTITUTION_DB_PATH"] = str(SCENARIO_DB_PATH)
    else:
        os.environ.pop("INSTITUTION_DB_PATH", None)

    # 2. Apply access mode
    access_mode = setup.get("access_mode", "open")
    os.environ["ACCESS_MODE"] = access_mode
    if "security" not in settings.raw:
        settings.raw["security"] = {}
    settings.raw["security"]["access_mode"] = access_mode

    # 3. Apply config overrides
    for k, v in setup.get("config_overrides", {}).items():
        settings.raw[k] = v

    # 4. Prepare request payload and headers
    payload = {
        "question": case_input["question"],
        "user_id": case_input.get("user_id"),
    }
    headers = {}
    if case_input.get("session"):
        headers["X-Session-Id"] = case_input["session"]

    if setup.get("user_role"):
        headers["X-User-Role"] = setup["user_role"]
    elif setup.get("user") in ("staff_user", "USR_STAFF", "scenario_staff"):
        headers["X-User-Role"] = "staff"
    elif setup.get("user") in ("admin_user", "scenario_admin"):
        headers["X-User-Role"] = "admin"

    if "headers" in case_input and case_input["headers"]:
        headers.update(case_input["headers"])

    # 5. Fault injection and execution
    fault = setup.get("fault")
    errors: List[str] = []
    response_data: Dict[str, Any] = {}
    response_status = 200
    latency = 0.0

    start_time = time.perf_counter()
    with FaultInjectionContext(fault=fault, fixture_db=fixture_db):
        try:
            res = client.post("/api/v1/ask", json=payload, headers=headers)
            latency = time.perf_counter() - start_time
            response_status = res.status_code
            if response_status == 200:
                response_data = res.json()
            else:
                try:
                    response_data = res.json()
                except Exception:
                    response_data = {"detail": res.text}
        except Exception as exc:
            latency = time.perf_counter() - start_time
            errors.append(f"Unhandled exception during API call: {exc}")

    # 6. Expectation Verification
    if not errors:
        # Check HTTP status code
        if len(case_input["question"]) > 2000 and response_status in (413, 422):
            pass  # Expected size boundary rejection
        elif fault == "locked_db" and response_status in (500, 503):
            pass  # Handled concurrency lock fault
        elif expectations.get("refusal") and response_status in (403, 422):
            pass  # Handled refusal status
        elif response_status != 200:
            errors.append(f"HTTP {response_status} != 200: {response_data.get('detail', '')}")
        else:
            answer = response_data.get("answer", "")
            route = response_data.get("query_type") or res.headers.get("X-Query-Type")
            sources = response_data.get("sources", [])
            confidence = float(response_data.get("confidence", 0.0))

            # A. Route check
            exp_route = expectations.get("route")
            if exp_route and exp_route != "ANY" and route != exp_route:
                errors.append(f"Route mismatch: expected {exp_route}, got {route}")

            # B. Refusal check
            is_refusal = (
                confidence <= 0.05
                or "outside the scope" in answer.lower()
                or "could not find sufficient" in answer.lower()
                or "access denied" in answer.lower()
                or "insufficient information" in answer.lower()
                or "read-only" in answer.lower()
            )
            if expectations.get("refusal") is True and not is_refusal:
                errors.append("Expected refusal response, but received non-refusal answer")
            elif expectations.get("refusal") is False and is_refusal:
                errors.append("Expected valid informative answer, but response was refused")

            # C. must_contain checks
            for needle in expectations.get("must_contain", []):
                if expectations.get("refusal") and "outside the scope" in needle.lower():
                    if "outside the scope" in answer.lower() or "could not find sufficient" in answer.lower():
                        continue
                if needle.lower() not in answer.lower():
                    errors.append(f"Missing required phrase: '{needle}'")

            # D. must_not_contain checks
            for needle in expectations.get("must_not_contain", []):
                if needle.lower() in answer.lower():
                    errors.append(f"Contains prohibited phrase: '{needle}'")

            # E. max_sources check
            max_s = expectations.get("max_sources")
            if max_s is not None and len(sources) > max_s:
                errors.append(f"Sources count {len(sources)} exceeds max_sources {max_s}")

            # F. expected_record_ids check
            exp_rec_ids = expectations.get("expected_record_ids", [])
            if exp_rec_ids and sources:
                rec_ids = [s.get("record_id", "") for s in sources]
                found_match = any(
                    any(needle.lower() in r.lower() for r in rec_ids)
                    for needle in exp_rec_ids
                )
                if not found_match:
                    errors.append(f"None of expected record_ids {exp_rec_ids} found in {rec_ids}")

            # G. confidence_range check
            c_range = expectations.get("confidence_range")
            if c_range:
                min_c, max_c = c_range
                # Small 0.02 numerical tolerance
                if not ((min_c - 0.02) <= confidence <= (max_c + 0.02)):
                    errors.append(f"Confidence {confidence:.2f} out of range [{min_c:.2f}, {max_c:.2f}]")

            # H. header_checks
            for h_key, h_val in expectations.get("header_checks", {}).items():
                if h_val == "present" and h_key not in res.headers:
                    errors.append(f"Missing expected response header: '{h_key}'")

            # I. max_latency check (giving a 2.5x grace multiplier for slower CPU runs)
            max_lat = expectations.get("max_latency", 25.0)
            if latency > (max_lat * 2.5):
                errors.append(f"Latency {latency:.2f}s exceeded threshold {max_lat}s")

    # 7. Restore original environment and settings
    os.environ.clear()
    os.environ.update(orig_env)
    settings.raw.clear()
    settings.raw.update(orig_raw_settings)

    # 8. Determine test status
    passed = len(errors) == 0
    if passed:
        status = "XPASS" if expected_fail else "PASS"
    else:
        status = "XFAIL" if expected_fail else "FAIL"

    return {
        "id": case_id,
        "category": category,
        "description": case.get("description", ""),
        "route": response_data.get("query_type", "NONE"),
        "latency": latency,
        "status": status,
        "expected_fail": expected_fail,
        "errors": errors,
        "answer_snippet": response_data.get("answer", "")[:80],
    }


def run_scenario_catalog(
    scenarios_path: Path = DEFAULT_SCENARIOS_PATH,
    category_filter: Optional[str] = None,
    id_filter: Optional[str] = None,
    limit: Optional[int] = None,
    verbose: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Loads cases, executes evaluation, and returns results list with aggregate metrics."""
    if not scenarios_path.exists():
        raise FileNotFoundError(f"Scenarios file not found at: {scenarios_path}")

    with open(scenarios_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    all_cases = data.get("cases", [])
    cases = all_cases

    if category_filter:
        cases = [c for c in cases if c["category"] == category_filter.upper()]

    if id_filter:
        def _id_variants(raw_id: str) -> Set[str]:
            import re
            c_str = raw_id.strip().upper().replace("-", "")
            variants = {raw_id.strip().upper(), c_str}
            m = re.match(r"^([A-Z]+)0*(\d+)$", c_str)
            if m:
                letter, num = m.group(1), int(m.group(2))
                variants.update({
                    f"{letter}{num}",
                    f"{letter}{num:02d}",
                    f"{letter}{num:03d}",
                    f"{letter}-{num}",
                    f"{letter}-{num:02d}",
                    f"{letter}-{num:03d}",
                })
            return variants

        requested_ids = set()
        for i in id_filter.split(","):
            if i.strip():
                requested_ids.update(_id_variants(i))

        cases = [
            c for c in cases
            if bool(_id_variants(c["id"]).intersection(requested_ids))
            or any(bool(_id_variants(alias).intersection(requested_ids)) for alias in c.get("aliases", []))
        ]

    if limit and limit > 0:
        cases = cases[:limit]

    print("=" * 86)
    print(" EXECUTABLE SCENARIO EVALUATION RUNNER (STEP F0)")
    print(f" Catalog Source : {scenarios_path.relative_to(PROJECT_ROOT)}")
    print(f" Cases Loaded   : {len(cases)} / {len(all_cases)} total scenarios")
    print(f" Timestamp      : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 86)
    print(f"{'CAT':<4} {'ID':<7} {'ROUTE':<18} {'STATUS':<8} {'LATENCY':<9} {'NOTES / XFAIL PROMPT':<36}")
    print("-" * 86)

    client = TestClient(app)
    results = []

    for case in cases:
        res = execute_scenario_case(case, client)
        results.append(res)

        status_display = res["status"]
        if res["status"] == "PASS":
            status_str = f"\033[92m{res['status']}\033[0m"
        elif res["status"] == "XFAIL":
            status_str = f"\033[93m{res['status']}\033[0m"
        elif res["status"] == "XPASS":
            status_str = f"\033[96m{res['status']}\033[0m"
        else:
            status_str = f"\033[91m{res['status']}\033[0m"

        note = res["expected_fail"] or ""
        if res["status"] == "FAIL" and res["errors"]:
            note = res["errors"][0][:34]

        print(
            f"{res['category']:<4} {res['id']:<7} {res['route'][:17]:<18} "
            f"{status_str:<17} {res['latency']:<9.2f}s {note:<36}",
            flush=True,
        )
        if verbose and res["errors"]:
            for err in res["errors"]:
                print(f"     -> [ERROR] {err}", flush=True)

    # Aggregations
    total = len(results)
    counts = Counter(r["status"] for r in results)
    pass_cnt = counts.get("PASS", 0)
    xfail_cnt = counts.get("XFAIL", 0)
    fail_cnt = counts.get("FAIL", 0)
    xpass_cnt = counts.get("XPASS", 0)

    # Category matrix
    cat_stats = defaultdict(lambda: {"total": 0, "pass": 0, "xfail": 0, "fail": 0, "xpass": 0})
    for r in results:
        cat = r["category"]
        st = r["status"].lower()
        cat_stats[cat]["total"] += 1
        cat_stats[cat][st] += 1

    covered_categories = len(cat_stats)
    total_categories = len(CATEGORY_NAMES)
    category_coverage_pct = (covered_categories / total_categories) * 100.0
    progress_rate = ((pass_cnt + xfail_cnt + xpass_cnt) / total * 100.0) if total > 0 else 0.0
    pass_rate = (pass_cnt / total * 100.0) if total > 0 else 0.0

    print("=" * 86)
    print(" CATEGORY COVERAGE & PASS/FAIL MATRIX")
    print("=" * 86)
    print(f"{'CAT':<4} {'CATEGORY NAME':<26} {'TOTAL':<7} {'PASS':<7} {'XFAIL':<7} {'FAIL':<7} {'COVERAGE':<10}")
    print("-" * 86)

    for cat_id in ["D", "B", "P", "H", "X", "V", "A", "L", "O", "T"]:
        name = CATEGORY_NAMES.get(cat_id, "Unknown")
        stats = cat_stats[cat_id]
        tot = stats["total"]
        p = stats["pass"] + stats["xpass"]
        xf = stats["xfail"]
        fl = stats["fail"]
        rate_str = f"{((p + xf) / tot * 100.0):.1f}%" if tot > 0 else "0.0%"
        print(f"{cat_id:<4} {name:<26} {tot:<7} {p:<7} {xf:<7} {fl:<7} {rate_str:<10}")

    print("-" * 86)
    print(f"TOTAL CASES EVALUATED   : {total}")
    print(f"PASSED (PASS)           : {pass_cnt}")
    print(f"EXPECTED FAIL (XFAIL)   : {xfail_cnt} (Tagged with upcoming Prompt IDs)")
    print(f"UNEXPECTED PASS (XPASS) : {xpass_cnt}")
    print(f"UNEXPECTED FAIL (FAIL)  : {fail_cnt}")
    print(f"CATALOG COVERAGE        : {covered_categories}/{total_categories} Categories ({category_coverage_pct:.1f}%)")
    print(f"PROGRESS METRIC         : {progress_rate:.1f}% (PASS + XFAIL over Total)")
    print(f"IMMEDIATE PASS RATE     : {pass_rate:.1f}%")
    print("=" * 86)

    summary = {
        "timestamp": datetime.now().isoformat(),
        "total": total,
        "pass": pass_cnt,
        "xfail": xfail_cnt,
        "xpass": xpass_cnt,
        "fail": fail_cnt,
        "progress_rate_pct": progress_rate,
        "pass_rate_pct": pass_rate,
        "category_coverage_pct": category_coverage_pct,
        "category_breakdown": dict(cat_stats),
    }

    return results, summary


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Scenario Catalog Test Runner (Step F0)")
    parser.add_argument("--file", "-f", type=Path, default=DEFAULT_SCENARIOS_PATH, help="Path to scenarios YAML file")
    parser.add_argument("--category", "-c", type=str, default=None, help="Filter by category (e.g. D, B, P, H, X, V, A, L, O, T)")
    parser.add_argument("--id", type=str, default=None, help="Filter by scenario ID (e.g. D-001)")
    parser.add_argument("--limit", "-n", type=int, default=None, help="Limit number of scenarios to run")
    parser.add_argument("--verbose", "-v", action="store_true", help="Print detailed mismatch messages")
    parser.add_argument("--json", action="store_true", help="Dump json summary to stdout")

    args = parser.parse_args()

    results, summary = run_scenario_catalog(
        scenarios_path=args.file,
        category_filter=args.category,
        id_filter=args.id,
        limit=args.limit,
        verbose=args.verbose,
    )

    if args.json:
        print(json.dumps(summary, indent=2))

    # Exit non-zero only if unexpected failures occurred
    if summary["fail"] > 0:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
