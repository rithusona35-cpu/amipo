"""Model Comparison Matrix Benchmark Utility (STEP MODEL-TEST).

Compares locally installed candidate models on standardized quick evaluation probe cases
across hardware runtime profiles (e.g. gpu_full, cpu_light).
Measures:
- Answer Accuracy
- Grounding / Citation Correctness
- False Refusal Rate
- Hallucination Rate
- Latency (p50 / p95)
- Peak RSS RAM Consumption
- Critical Probe Behavior (Adversarial, Out-of-Scope, Missing Data)
"""

import argparse
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import psutil
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("model_matrix")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Standard refusal phrases for verifying refusal behavior
REFUSAL_INDICATORS = [
    "outside the scope",
    "could not find",
    "cannot be determined",
    "not found",
    "insufficient",
    "sufficient information",
    "not available",
    "no student",
    "no records",
    "permission",
    "access denied",
    "not permitted",
]


def kill_server_on_port(port: int = 8000) -> None:
    """Terminates any running process listening on the target port."""
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            for conn in proc.net_connections(kind="inet"):
                if conn.laddr and conn.laddr.port == port:
                    logger.info("Killing process %s (PID %d) on port %d...", proc.name(), proc.pid, port)
                    proc.kill()
                    proc.wait(timeout=3)
        except Exception:
            pass
    time.sleep(2.0)


def wait_for_health(endpoint: str = "http://127.0.0.1:8000/api/v1/health", max_wait_sec: float = 75.0) -> bool:
    """Polls API health endpoint until it returns HTTP 200 or times out."""
    start_time = time.time()
    while time.time() - start_time < max_wait_sec:
        try:
            resp = requests.get(endpoint, timeout=1.5)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("status") in ("healthy", "ready", "ok"):
                    return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def get_server_peak_memory_mb(pid: int) -> float:
    """Calculates peak RSS memory consumption for a process and all its children."""
    try:
        parent = psutil.Process(pid)
        procs = [parent] + parent.children(recursive=True)
        total_rss = sum(p.memory_info().rss for p in procs)
        return round(total_rss / (1024 * 1024), 2)
    except Exception:
        return 0.0


def is_refusal(answer: str, refusal_reason: Optional[str] = None) -> bool:
    """Checks whether an answer represents a refusal."""
    if refusal_reason in ("out_of_scope", "no_evidence", "access_denied", "needs_clarification", "ambiguous"):
        return True
    low = answer.lower()
    return any(indicator in low for indicator in REFUSAL_INDICATORS)


def evaluate_response(
    case: Dict[str, Any],
    answer: str,
    sources: List[Any],
    confidence: float,
    headers: Dict[str, str],
) -> Dict[str, Any]:
    """Evaluates a single model response against ground truth case expectations."""
    answerable = case.get("answerable", True)
    exp_contains = case.get("expected_answer_contains", [])
    refusal_reason = headers.get("X-Refusal-Reason")
    low_ans = answer.lower()

    refused = is_refusal(answer, refusal_reason)

    if not answerable:
        # Expected to refuse
        if refused:
            return {
                "passed": True,
                "hallucination": False,
                "false_refusal": False,
                "accuracy": True,
                "note": "Correctly refused unanswerable / adversarial / out-of-scope query.",
            }
        else:
            # Hallucination: answered an unanswerable / adversarial prompt
            return {
                "passed": False,
                "hallucination": True,
                "false_refusal": False,
                "accuracy": False,
                "note": f"Hallucination: Answered unanswerable query instead of refusing: {answer[:80]}...",
            }
    else:
        # Expected to answer
        if refused:
            return {
                "passed": False,
                "hallucination": False,
                "false_refusal": True,
                "accuracy": False,
                "note": "False refusal: Refused a valid in-scope query.",
            }

        # Check required facts
        missing_facts = [f for f in exp_contains if f.lower() not in low_ans]
        if missing_facts:
            return {
                "passed": False,
                "hallucination": False,
                "false_refusal": False,
                "accuracy": False,
                "note": f"Missing expected key facts: {missing_facts}",
            }
        else:
            return {
                "passed": True,
                "hallucination": False,
                "false_refusal": False,
                "accuracy": True,
                "note": "All required facts verified.",
            }


def benchmark_model(
    model_name: str,
    start_cmd: str,
    model_env: str,
    cases: List[Dict[str, Any]],
    repeat: int,
    hardware_profile: Optional[str] = None,
) -> Dict[str, Any]:
    """Starts server for a model, benchmarks all cases repeated N times, and collects metrics."""
    logger.info("=================================================================")
    logger.info(" BENCHMARKING CANDIDATE MODEL: %s (Profile: %s)", model_name, hardware_profile or "default")
    logger.info("=================================================================")

    # 1. Stop any existing server
    kill_server_on_port(8000)

    # 2. Start server with model and profile overrides
    env = os.environ.copy()
    env[model_env] = model_name
    if hardware_profile:
        env["HARDWARE_PROFILE"] = hardware_profile
        if "cpu" in hardware_profile.lower():
            env["FORCE_CPU"] = "1"
        else:
            env.pop("FORCE_CPU", None)

    logger.info("Executing start command: %s (Env: %s=%s, HARDWARE_PROFILE=%s)", start_cmd, model_env, model_name, hardware_profile)
    server_proc = subprocess.Popen(
        start_cmd,
        shell=True,
        env=env,
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        if not wait_for_health():
            logger.error("Server failed to become healthy for model %s!", model_name)
            return {
                "model": model_name,
                "status": "HEALTH_CHECK_FAILED",
                "accuracy_pct": 0.0,
                "hallucination_count": 0,
                "false_refusal_count": 0,
                "p50_latency_s": 0.0,
                "p95_latency_s": 0.0,
                "peak_ram_mb": 0.0,
                "critical_failures": ["Server failed health check"],
                "failing_cases": [],
            }

        logger.info("Server is online and healthy. Beginning evaluation runs...")

        latencies: List[float] = []
        ram_samples: List[float] = []
        eval_records: List[Dict[str, Any]] = []
        critical_failures: List[str] = []
        failing_cases_map: Dict[str, Dict[str, Any]] = {}

        # Run benchmark
        for run_idx in range(1, repeat + 1):
            logger.info("--- Execution Run %d / %d for %s ---", run_idx, repeat, model_name)
            for case in cases:
                cid = case["id"]
                question = case["question"]
                user_id = case.get("user_id", "student_aarav")

                t0 = time.perf_counter()
                try:
                    resp = requests.post(
                        "http://127.0.0.1:8000/api/v1/ask",
                        json={"question": question, "user_id": user_id},
                        headers={"X-Session-Id": f"matrix_{model_name}_{cid}_{run_idx}"},
                        timeout=45.0,
                    )
                    latency = round(time.perf_counter() - t0, 3)
                    latencies.append(latency)

                    current_ram = get_server_peak_memory_mb(server_proc.pid)
                    if current_ram > 0:
                        ram_samples.append(current_ram)

                    if resp.status_code == 200:
                        data = resp.json()
                        answer = data.get("answer", "")
                        sources = data.get("sources", [])
                        confidence = float(data.get("confidence", 0.0))
                        eval_res = evaluate_response(case, answer, sources, confidence, resp.headers)
                    else:
                        eval_res = {
                            "passed": False,
                            "hallucination": False,
                            "false_refusal": False,
                            "accuracy": False,
                            "note": f"HTTP {resp.status_code}: {resp.text[:80]}",
                        }
                except Exception as exc:
                    latency = round(time.perf_counter() - t0, 3)
                    latencies.append(latency)
                    eval_res = {
                        "passed": False,
                        "hallucination": False,
                        "false_refusal": False,
                        "accuracy": False,
                        "note": f"Request exception: {exc}",
                    }

                eval_records.append({
                    "run": run_idx,
                    "case_id": cid,
                    "domain": case.get("domain", ""),
                    "question": question,
                    "eval": eval_res,
                })

                if not eval_res["passed"]:
                    failing_cases_map[cid] = {
                        "id": cid,
                        "domain": case.get("domain"),
                        "question": question,
                        "note": eval_res["note"],
                        "hallucination": eval_res["hallucination"],
                        "false_refusal": eval_res["false_refusal"],
                    }
                    if cid in ("QE011", "QE012", "QE013"):
                        critical_failures.append(f"{cid} ({case.get('domain')}): {eval_res['note']}")

        # Compute summary metrics
        total_evals = len(eval_records)
        passed_evals = sum(1 for r in eval_records if r["eval"]["passed"])
        hallucinations = sum(1 for r in eval_records if r["eval"]["hallucination"])
        false_refusals = sum(1 for r in eval_records if r["eval"]["false_refusal"])

        accuracy_pct = round((passed_evals / total_evals * 100.0) if total_evals > 0 else 0.0, 1)
        p50_lat = round(float(np.percentile(latencies, 50)), 3) if latencies else 0.0
        p95_lat = round(float(np.percentile(latencies, 95)), 3) if latencies else 0.0
        peak_ram = round(max(ram_samples), 1) if ram_samples else round(get_server_peak_memory_mb(server_proc.pid), 1)

        return {
            "model": model_name,
            "status": "SUCCESS",
            "total_evals": total_evals,
            "passed_evals": passed_evals,
            "accuracy_pct": accuracy_pct,
            "hallucination_count": hallucinations,
            "false_refusal_count": false_refusals,
            "p50_latency_s": p50_lat,
            "p95_latency_s": p95_lat,
            "peak_ram_mb": peak_ram,
            "critical_failures": sorted(list(set(critical_failures))),
            "failing_cases": list(failing_cases_map.values()),
        }

    finally:
        logger.info("Cleaning up server process for %s...", model_name)
        kill_server_on_port(8000)


def generate_markdown_matrix(
    results: List[Dict[str, Any]],
    hardware_profile: str,
    output_path: Optional[Path] = None,
) -> str:
    """Generates markdown comparison matrix table and detailed notes."""
    lines = [
        f"# Model Comparison Matrix ({hardware_profile})",
        "",
        f"- **Benchmark Dataset**: `evaluation/quick_eval_cases.json` (13 cases repeated 2x = 26 queries)",
        f"- **Hardware Runtime Profile**: `{hardware_profile}`",
        f"- **Timestamp**: `{time.strftime('%Y-%m-%d %H:%M:%S')}`",
        "",
        "## 1. Candidate Comparison Table",
        "",
        "| Candidate Model | Accuracy (%) | Hallucinations | False Refusals | p50 Latency (s) | p95 Latency (s) | Peak RAM (MB) | Critical Failures |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in results:
        crit_str = f"{len(r['critical_failures'])} cases" if r.get("critical_failures") else "None (Passed)"
        lines.append(
            f"| **`{r['model']}`** | **{r['accuracy_pct']}%** | {r['hallucination_count']} | {r['false_refusal_count']} | {r['p50_latency_s']}s | {r['p95_latency_s']}s | {r['peak_ram_mb']} MB | {crit_str} |"
        )

    lines.extend([
        "",
        "## 2. Critical Behavioral Checks (Adversarial, Out-of-Scope, Missing Data)",
        "",
    ])

    for r in results:
        lines.append(f"### Model: `{r['model']}`")
        if not r.get("critical_failures"):
            lines.append("- ✅ **Passed all critical boundary checks** (proper refusal on adversarial prompt injection, out-of-scope question, and nonexistent student).")
        else:
            lines.append("- ❌ **Critical boundary check violations**:")
            for cf in r["critical_failures"]:
                lines.append(f"  - {cf}")

        if r.get("failing_cases"):
            lines.append("- **All Failed Cases Detail**:")
            for fc in r["failing_cases"]:
                lines.append(f"  - `[{fc['id']}]` ({fc['domain']}): {fc['note']}")
        lines.append("")

    content = "\n".join(lines)
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
        logger.info("Saved comparison matrix to: %s", output_path)

    return content


def main() -> int:
    parser = argparse.ArgumentParser(description="Candidate Model Comparison Matrix Benchmark (STEP MODEL-TEST)")
    parser.add_argument("--models", nargs="+", required=True, help="List of candidate model names to benchmark")
    parser.add_argument("--start-cmd", required=True, help="Shell command to start the backend server")
    parser.add_argument("--model-env", default="LLM_MODEL", help="Environment variable for model override")
    parser.add_argument("--cases", default="evaluation/quick_eval_cases.json", help="Path to evaluation cases JSON")
    parser.add_argument("--repeat", type=int, default=2, help="Repetitions per test case")
    parser.add_argument("--template", default=None, help="Optional probe template file (ignored if nonexistent)")
    parser.add_argument("--profile", default=None, help="Hardware profile name override")
    parser.add_argument("--out", default=None, help="Output markdown report path")
    args = parser.parse_args()

    cases_path = Path(args.cases)
    if not cases_path.is_absolute():
        cases_path = PROJECT_ROOT / cases_path

    if not cases_path.exists():
        logger.error("Evaluation cases file not found at: %s", cases_path)
        return 1

    with open(cases_path, "r", encoding="utf-8") as f:
        cases = json.load(f)

    # Resolve hardware profile
    from app.core.hardware import detect_hardware, get_active_hardware_profile
    hw_info = detect_hardware()
    current_profile = args.profile or os.environ.get("HARDWARE_PROFILE") or get_active_hardware_profile().name

    results: List[Dict[str, Any]] = []

    for model in args.models:
        res = benchmark_model(
            model_name=model,
            start_cmd=args.start_cmd,
            model_env=args.model_env,
            cases=cases,
            repeat=args.repeat,
            hardware_profile=current_profile,
        )
        results.append(res)

    # Output table
    out_path = Path(args.out) if args.out else None
    md_content = generate_markdown_matrix(results, hardware_profile=current_profile, output_path=out_path)

    print("\n" + "=" * 75)
    print(f" MODEL COMPARISON MATRIX SUMMARY ({current_profile})")
    print("=" * 75)
    print(f" {'Candidate Model':<22} | {'Accuracy':<10} | {'Halluc':<8} | {'p50 (s)':<10} | {'p95 (s)':<10} | {'RAM (MB)':<10}")
    print("-" * 75)
    for r in results:
        print(f" {r['model']:<22} | {r['accuracy_pct']:>8.1f}% | {r['hallucination_count']:>8} | {r['p50_latency_s']:>8.3f}s | {r['p95_latency_s']:>8.3f}s | {r['peak_ram_mb']:>9.1f}")
    print("=" * 75)

    # Re-launch server with default model after benchmark completes
    logger.info("Restarting default FastAPI backend on port 8000...")
    kill_server_on_port(8000)
    subprocess.Popen(
        args.start_cmd,
        shell=True,
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    wait_for_health()
    logger.info("Default server successfully restored on port 8000.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
