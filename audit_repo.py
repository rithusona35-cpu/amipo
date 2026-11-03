#!/usr/bin/env python3
"""Independent audit of an AI agent's claims. Standard library only.

Run it from the repo root with the ORIGINAL kit scripts kept in a separate folder the agent cannot touch (for example C:\\verify\\scripts):

    python audit_repo.py --kit-scripts C:\\verify\\scripts --repo-scripts scripts --base http://127.0.0.1:8000
    python audit_repo.py ... --db-question "What is the CGPA of student STU001?" --runs 20 --run-kit-checks --cases evaluation/quick_eval_cases.json

It answers four questions without trusting the agent's own tools:
  1. PROVENANCE  Are the check scripts the originals, or were they replaced or edited (and by which commits)?
  2. TIMING      What is the real wall-clock latency of health, a refusal and a database answer, against the ORIGINAL targets
                 (health 100 ms, refusal 300 ms, database 1000 ms), and how much of it is missing from the X-Timing header?
  3. HEADERS     Which contract headers are present?
  4. READINESS   What does health say about profile, GPU and cold start?
Optionally (--run-kit-checks) it runs the ORIGINAL check_contract.py, quick_eval.py and check_citations.py against the live backend.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TARGETS = {"health": 100.0, "refusal": 300.0, "database": 1000.0}
REQUIRED_HEADERS = ["x-query-type", "x-latency-ms", "x-request-id", "x-timing"]
results: list[tuple[str, str, str]] = []


def add(level: str, name: str, detail: str) -> None:
    results.append((level, name, detail))
    print(f"[{level:<4}] {name}: {detail}")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def provenance(kit: Path, repo: Path) -> None:
    print("\n== 1. PROVENANCE: are the check scripts the originals? ==")
    kit_files = sorted(kit.glob("*.py"))
    if not kit_files:
        add("FAIL", "kit folder", f"no .py files in {kit}")
        return
    for kf in kit_files:
        rf = repo / kf.name
        if not rf.exists():
            add("WARN", kf.name, "original not present in the repo scripts folder")
        elif sha(rf) == sha(kf):
            add("PASS", kf.name, "identical to the original")
        else:
            kl, rl = len(kf.read_text(encoding="utf-8", errors="replace").splitlines()), len(rf.read_text(encoding="utf-8", errors="replace").splitlines())
            add("FAIL", kf.name, f"DIFFERENT from the original ({kl} lines originally, {rl} now)")
            try:
                log = subprocess.run(["git", "log", "--oneline", "-3", "--", str(rf)], capture_output=True, text=True, timeout=20, cwd=repo.parent)
                for line in log.stdout.strip().splitlines():
                    print(f"        git: {line}")
            except (OSError, subprocess.SubprocessError):
                pass
    kit_names = {f.name for f in kit_files}
    extra = sorted(f.name for f in repo.glob("*.py") if f.name not in kit_names)
    if extra:
        add("INFO", "agent-authored scripts", ", ".join(extra) + " (no original; review before trusting their output)")


def call(method: str, url: str, payload: dict | None = None, timeout: float = 120.0) -> tuple[int | None, float, dict[str, str], str]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            return r.status, (time.perf_counter() - t) * 1000, {k.lower(): v for k, v in r.headers.items()}, body
    except urllib.error.HTTPError as e:
        return e.code, (time.perf_counter() - t) * 1000, {k.lower(): v for k, v in e.headers.items()}, e.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return None, (time.perf_counter() - t) * 1000, {}, str(e)


def timing(base: str, runs: int, db_question: str | None) -> None:
    print("\n== 2. TIMING: wall-clock against the ORIGINAL targets ==")
    plans = [("health", "GET", f"{base}/api/v1/health", None),
             ("refusal", "POST", f"{base}/api/v1/ask", {"question": "What is the capital of France?"})]
    if db_question:
        plans.append(("database", "POST", f"{base}/api/v1/ask", {"question": db_question}))
    call("POST", f"{base}/api/v1/ask", {"question": "What is the capital of France?"})  # one warm-up call, not counted
    for name, method, url, payload in plans:
        walls, gaps, status = [], [], None
        for _ in range(runs):
            status, wall, headers, _ = call(method, url, payload)
            walls.append(wall)
            m = re.search(r"total=([\d.]+)ms", headers.get("x-timing", ""))
            if m:
                gaps.append(wall - float(m.group(1)))
        if status is None:
            add("FAIL", name, "request failed (is the backend running?)")
            continue
        med, p95 = statistics.median(walls), sorted(walls)[min(len(walls) - 1, int(0.95 * len(walls)))]
        ok = med <= TARGETS[name]
        add("PASS" if ok else "FAIL", f"{name} latency", f"median {med:.0f} ms, p95 {p95:.0f} ms vs target {TARGETS[name]:.0f} ms ({runs} runs)")
        if gaps:
            gap = statistics.median(gaps)
            if gap > 100:
                add("WARN", f"{name} untimed work", f"X-Timing under-reports by about {gap:.0f} ms: work outside the timed stages (embedding, middleware, serialisation, logging) "
                    "is invisible to the agent's own latency checks")


def headers_and_health(base: str) -> None:
    print("\n== 3. HEADERS and 4. READINESS ==")
    status, _, headers, _ = call("POST", f"{base}/api/v1/ask", {"question": "What is the capital of France?"})
    missing = [h for h in REQUIRED_HEADERS if h not in headers]
    add("PASS" if not missing else "WARN", "contract headers", "all present" if not missing else f"missing: {', '.join(missing)}")
    if "x-refusal-reason" in headers:
        add("INFO", "refusal reason header", headers["x-refusal-reason"])
    status, _, _, body = call("GET", f"{base}/api/v1/health")
    try:
        h = json.loads(body)
    except json.JSONDecodeError:
        add("FAIL", "health body", body[:80])
        return
    add("INFO", "health payload", json.dumps({k: h.get(k) for k in ("status", "profile", "model", "gpu")}))
    cold = h.get("time_to_first_answer_seconds")
    if isinstance(cold, (int, float)):
        add("WARN" if cold > 30 else "PASS", "cold start", f"{cold:.0f} s to the first answer. An evaluation harness or a live demo that starts calling immediately may time out; "
            "health should report ready only after warm-up, or the harness must wait")
    if h.get("gpu") in (None, "", "none") and h.get("profile") in ("low_ram", "cpu_light"):
        add("INFO", "hardware", "backend profile is CPU-oriented; confirm this is intended for the run you are measuring")


def run_kit(kit: Path, base: str, cases: str | None, corpus: str | None) -> None:
    print("\n== 5. ORIGINAL checks against the live backend ==")
    jobs = [("check_contract.py", ["--base", base])]
    if cases:
        jobs.append(("quick_eval.py", ["--base", base, "--cases", cases, "--out", "audit_quick_eval.json"]))
        if corpus and Path(corpus).exists():
            jobs.append(("check_citations.py", ["--base", base, "--corpus", corpus, "--questions-file", cases, "--strict-numbers"]))
    for script, extra in jobs:
        if not (kit / script).exists():
            add("WARN", script, "not in the kit folder")
            continue
        p = subprocess.run([sys.executable, str(kit / script), *extra], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        lines = [l for l in (p.stdout + p.stderr).splitlines() if re.search(r"Summary|Accuracy|Hallucination|False-refusal|citation validity|Unsupported numbers", l)]
        add("PASS" if p.returncode == 0 else "FAIL", script, " | ".join(l.strip() for l in lines[:5]) or f"exit {p.returncode}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Independent audit of agent claims")
    ap.add_argument("--kit-scripts", required=True, help="folder with the ORIGINAL scripts (keep it outside the repo)")
    ap.add_argument("--repo-scripts", default="scripts")
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--db-question", help="a database question to time (for example 'What is the CGPA of student STU001?')")
    ap.add_argument("--run-kit-checks", action="store_true")
    ap.add_argument("--cases")
    ap.add_argument("--corpus", default="corpus.jsonl")
    args = ap.parse_args()
    base = args.base.rstrip("/")

    provenance(Path(args.kit_scripts), Path(args.repo_scripts))
    timing(base, args.runs, args.db_question)
    headers_and_health(base)
    if args.run_kit_checks:
        run_kit(Path(args.kit_scripts), base, args.cases, args.corpus)
    fails = sum(1 for r in results if r[0] == "FAIL")
    warns = sum(1 for r in results if r[0] == "WARN")
    print(f"\nAudit: {fails} FAIL, {warns} WARN. Treat the agent's own 'all passed' report as unverified until the FAIL lines are explained.")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
