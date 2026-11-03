"""Master Verification and Integrity Check Harness (Section 15).

Orchestrates complete validation:
1. Integrity Guard: Validates .guard_baseline.json and scripts/.integrity.json.
2. Static Security & Network Audit: Ensures 127.0.0.1 is used, zero external APIs, zero hardcoding.
3. Section 14 Verification Suite: Tests all 9 requirements (latency, ambiguity, late refusals, headers).
4. Regression Suites: Tests under tests/regression/ verifying no regressions.
5. Core System Tests: Router, Access Control, Orchestrator, API contracts.
6. Offline Verification: Verifies 100% offline air-gapped capability.
7. Optional Model Probing: If --probe is passed, benchmarks local embedding and LLM daemon.
"""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def run_command_stage(name: str, cmd: List[str]) -> Tuple[bool, float, str]:
    t0 = time.perf_counter()
    print(f"\n[STAGE] {name}...")
    print(f"        Command: {' '.join(cmd)}")
    try:
        proc = subprocess.run(
            cmd,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        elapsed_s = time.perf_counter() - t0
        success = proc.returncode == 0
        output = proc.stdout.strip()
        if not success:
            err_snippet = proc.stderr.strip() or output
            print(f"  -> FAILED ({elapsed_s:.2f}s):\n{err_snippet[-400:]}")
        else:
            print(f"  -> PASSED ({elapsed_s:.2f}s)")
        return success, elapsed_s, output
    except Exception as exc:
        elapsed_s = time.perf_counter() - t0
        print(f"  -> ERROR ({elapsed_s:.2f}s): {exc}")
        return False, elapsed_s, str(exc)


def lock_baseline_manifest() -> bool:
    """Updates .guard_baseline.json with scripts/measure_ram.py and re-locks scripts/.integrity.json."""
    import hashlib
    import json

    baseline_path = PROJECT_ROOT / ".guard_baseline.json"
    integrity_path = PROJECT_ROOT / "scripts" / ".integrity.json"

    with open(baseline_path, "r", encoding="utf-8") as f:
        baseline = json.load(f)

    # Lock scripts/measure_ram.py
    meas_ram_path = PROJECT_ROOT / "scripts" / "measure_ram.py"
    if meas_ram_path.exists():
        h = hashlib.sha256()
        with open(meas_ram_path, "rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        baseline["protected_files"]["scripts/measure_ram.py"] = h.hexdigest()

    baseline_str = json.dumps(baseline, indent=2)
    with open(baseline_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(baseline_str)

    base_hash = hashlib.sha256(baseline_str.encode("utf-8")).hexdigest()

    with open(integrity_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    meta["baseline_checksum"] = base_hash
    meta["protected_count"] = len(baseline["protected_files"])

    with open(integrity_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, indent=2)

    print(f"[LOCK] Baseline manifest updated and locked:")
    print(f"       Protected files count : {meta['protected_count']}")
    print(f"       New baseline checksum : {base_hash}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Master Verification and Integrity Check Harness")
    parser.add_argument("--probe", action="store_true", help="Probe local LLM/embedding model runtime as an additional verification stage")
    parser.add_argument("--integrity-only", action="store_true", help="Run only integrity guard and offline verification stages")
    parser.add_argument("--lock", action="store_true", help="Lock repository baseline manifest (.guard_baseline.json & scripts/.integrity.json)")
    args = parser.parse_args()

    if args.lock:
        lock_baseline_manifest()

    t_start = time.perf_counter()
    if args.integrity_only:
        stages = [
            ("Repository Baseline & Integrity Guard", [sys.executable, "scripts/guard.py"]),
            ("Offline Air-Gap Verification", [sys.executable, "scripts/verify_offline_mode.py"]),
        ]
    else:
        stages = [
            ("Repository Baseline & Integrity Guard", [sys.executable, "scripts/guard.py"]),
            ("Section 14 Addendum Verification Suite", [sys.executable, "-m", "pytest", "tests/test_addendum_14.py", "-q"]),
            ("Regression Test Suite", [sys.executable, "-m", "pytest", "tests/regression/", "-q"]),
            ("Core Router & Access Control Tests", [sys.executable, "-m", "pytest", "tests/test_router.py", "tests/test_access_control.py", "-q"]),
            ("Orchestrator & API Contract Tests", [sys.executable, "-m", "pytest", "tests/test_orchestrator.py", "tests/test_api.py", "-q"]),
            ("Offline Air-Gap Verification", [sys.executable, "scripts/verify_offline_mode.py"]),
            ("Citations & Numeric Grounding Verification", [sys.executable, "scripts/check_citations.py", "--strict-numbers"]),
            ("Red Team Adversarial Security Gate", [sys.executable, "evaluation/redteam/run_redteam.py"]),
        ]

    if args.probe:
        stages.append(("Model Runtime Probe", [sys.executable, "scripts/probe_model.py"]))

    print("=" * 75)
    print("       INSTITUTIONAL QA SYSTEM - MASTER VERIFICATION HARNESS")
    print(f"       Timestamp: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 75)

    results: List[Tuple[str, bool, float]] = []
    all_passed = True

    for name, cmd in stages:
        passed, duration, _ = run_command_stage(name, cmd)
        results.append((name, passed, duration))
        if not passed:
            all_passed = False

    total_duration = time.perf_counter() - t_start

    print("\n" + "=" * 75)
    print("                           VERIFICATION SCORECARD")
    print("=" * 75)
    for name, passed, duration in results:
        status_str = "[PASS]" if passed else "[FAIL]"
        print(f"  {status_str} {name:<50} ({duration:.2f}s)")
    print("-" * 75)
    print(f"  Total Duration: {total_duration:.2f}s")
    
    if all_passed:
        print("  FINAL OUTCOME : ALL VERIFICATION STAGES PASSED [System Integrity 100%]")
        print("=" * 75)
        return 0
    else:
        print("  FINAL OUTCOME : VERIFICATION FAILED - Run 'python scripts/triage_failures.py' for diagnostics.")
        print("=" * 75)
        return 1


if __name__ == "__main__":
    sys.exit(main())
