"""Guard script: Verifies repository integrity, immutable baseline assets, and anti-hardcoding rules (Section 15).

Rules enforced:
1. Checks that .guard_baseline.json matches scripts/.integrity.json.
2. Verifies SHA-256 hashes of all protected files (data/provided/, test cases, config schemas).
3. Verifies that evaluation expectations have not been tampered with.
4. Ensures no hardcoded answer shortcuts exist in the codebase.
5. Verifies internal URLs enforce 127.0.0.1 and never 'localhost'.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def check_baseline_integrity(baseline_path: Path, integrity_path: Path) -> Tuple[bool, str]:
    if not baseline_path.exists():
        return False, f"Missing baseline file: {baseline_path}"
    if not integrity_path.exists():
        return False, f"Missing integrity metadata: {integrity_path}"

    with open(integrity_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    expected_hash = meta.get("baseline_checksum")
    actual_hash = compute_sha256(baseline_path)
    if expected_hash != actual_hash:
        return False, f"Baseline checksum mismatch: expected {expected_hash}, got {actual_hash}"

    return True, "Baseline matches integrity manifest."


def check_protected_files(baseline: Dict) -> Tuple[List[str], List[str]]:
    passed: List[str] = []
    failed: List[str] = []

    protected = baseline.get("protected_files", {})
    for rel_path, expected_hash in protected.items():
        file_path = PROJECT_ROOT / rel_path
        if not file_path.exists():
            failed.append(f"{rel_path}: FILE MISSING")
            continue

        actual_hash = compute_sha256(file_path)
        if actual_hash != expected_hash:
            failed.append(f"{rel_path}: CHECKSUM MISMATCH (expected {expected_hash[:12]}..., got {actual_hash[:12]}...)")
        else:
            passed.append(rel_path)

    return passed, failed


def check_anti_hardcoding() -> List[str]:
    violations: List[str] = []
    app_dir = PROJECT_ROOT / "app"
    
    # Check for hardcoded exact matching of question strings
    pattern_q_equals = re.compile(r'if\s+(?:question|query)\s*==\s*["\']([^"\']{15,})["\']', re.IGNORECASE)
    
    for py_file in app_dir.rglob("*.py"):
        try:
            with open(py_file, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
            for idx, line in enumerate(lines, 1):
                clean = line.strip()
                if clean.startswith("#"):
                    continue
                match = pattern_q_equals.search(line)
                if match:
                    violations.append(f"{py_file.relative_to(PROJECT_ROOT)}:{idx}: Hardcoded question equality check: '{match.group(1)}'")
        except Exception:
            pass

    return violations


def check_no_localhost_urls() -> List[str]:
    violations: List[str] = []
    app_dir = PROJECT_ROOT / "app"

    for py_file in app_dir.rglob("*.py"):
        try:
            with open(py_file, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            # Match http://localhost or "localhost" as host/domain
            for m in re.finditer(r'https?://localhost(?::\d+)?', content):
                violations.append(f"{py_file.relative_to(PROJECT_ROOT)}: Found 'localhost' URL instead of 127.0.0.1: '{m.group(0)}'")
        except Exception:
            pass

    return violations


def main() -> int:
    parser = argparse.ArgumentParser(description="Repository Integrity and Baseline Guard")
    parser.add_argument("--quiet", action="store_true", help="Minimal output")
    args = parser.parse_args()

    baseline_path = PROJECT_ROOT / ".guard_baseline.json"
    integrity_path = PROJECT_ROOT / "scripts" / ".integrity.json"

    print("=" * 70)
    print("               REPOSITORY INTEGRITY GUARD (Section 15)")
    print("=" * 70)

    # 1. Baseline Manifest Integrity
    ok, msg = check_baseline_integrity(baseline_path, integrity_path)
    if not ok:
        print(f"[FAIL] Baseline Integrity: {msg}")
        return 1
    print(f"[PASS] Baseline Manifest: {msg}")

    with open(baseline_path, "r", encoding="utf-8") as f:
        baseline = json.load(f)

    # 2. Protected Files Checksums
    passed_files, failed_files = check_protected_files(baseline)
    print(f"[INFO] Verified {len(passed_files)} protected baseline files.")
    if failed_files:
        print(f"[FAIL] {len(failed_files)} protected files failed verification:")
        for fail_item in failed_files:
            print(f"       * {fail_item}")
        return 1
    print("[PASS] All protected files in data/provided/ and baseline match exact SHA-256 hashes.")

    # 3. Anti-Hardcoding Code Audit
    hardcode_violations = check_anti_hardcoding()
    if hardcode_violations:
        print(f"[FAIL] Found {len(hardcode_violations)} hardcoded answer/question shortcuts:")
        for v in hardcode_violations:
            print(f"       * {v}")
        return 1
    print("[PASS] Anti-hardcoding audit passed (no question equality shortcuts found).")

    # 4. Localhost URL Enforcement
    url_violations = check_no_localhost_urls()
    if url_violations:
        print(f"[FAIL] Found {len(url_violations)} localhost URL references (must use 127.0.0.1):")
        for v in url_violations:
            print(f"       * {v}")
        return 1
    print("[PASS] Network URL audit passed (127.0.0.1 enforced everywhere).")

    print("=" * 70)
    print("  RESULT: ALL GUARD CHECKS PASSED [Integrity Verified]")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
