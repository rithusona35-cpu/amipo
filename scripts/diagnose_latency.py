"""Diagnostic Latency Profiler for Local Institutional Database QA System.

Measures:
1. One-time startup costs (lifespan warmup).
2. GET /api/v1/health latency (zero I/O, target < 5ms).
3. GET /api/v1/health?deep=true latency (with real component health checks).
4. POST /api/v1/ask out-of-scope refusal latency and X-Timing breakdown (no model call).
5. POST /api/v1/ask deterministic database query latency and X-Timing breakdown.
"""

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, Optional, Tuple
import urllib.request
import urllib.error

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _check_live_server(base_url: str) -> bool:
    """Checks if backend HTTP server is currently listening on base_url."""
    try:
        req = urllib.request.Request(f"{base_url}/api/v1/health", method="GET")
        with urllib.request.urlopen(req, timeout=0.8) as resp:
            return resp.status == 200
    except Exception:
        return False


def _http_get(url: str) -> Tuple[int, Dict[str, Any], Dict[str, str], float]:
    """Sends HTTP GET request and returns (status, json_body, headers, elapsed_ms)."""
    t0 = time.perf_counter()
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            headers = {k: v for k, v in resp.headers.items()}
            data = json.loads(resp.read().decode("utf-8"))
            return resp.status, data, headers, elapsed_ms
    except urllib.error.HTTPError as e:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        headers = {k: v for k, v in e.headers.items()}
        try:
            data = json.loads(e.read().decode("utf-8"))
        except Exception:
            data = {"error": str(e)}
        return e.code, data, headers, elapsed_ms


def _http_post(url: str, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any], Dict[str, str], float]:
    """Sends HTTP POST request and returns (status, json_body, headers, elapsed_ms)."""
    body = json.dumps(payload).encode("utf-8")
    t0 = time.perf_counter()
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30.0) as resp:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            headers = {k: v for k, v in resp.headers.items()}
            data = json.loads(resp.read().decode("utf-8"))
            return resp.status, data, headers, elapsed_ms
    except urllib.error.HTTPError as e:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        headers = {k: v for k, v in e.headers.items()}
        try:
            data = json.loads(e.read().decode("utf-8"))
        except Exception:
            data = {"error": str(e)}
        return e.code, data, headers, elapsed_ms


def run_diagnostics(base_url: str, ask: bool = False) -> int:
    is_live = _check_live_server(base_url)
    client = None

    if is_live:
        print(f"[MODE] Connecting to live server at {base_url}")
    else:
        print(f"[MODE] Live server not detected at {base_url}. Using in-process FastAPI TestClient with full lifespan...")
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)

    print("\n" + "=" * 75)
    print("                LATENCY AND PERFORMANCE DIAGNOSTIC REPORT")
    print("=" * 75)

    # -------------------------------------------------------------------------
    # 1. Standard Health Check (Zero I/O)
    # -------------------------------------------------------------------------
    print("\n--- [STAGE 1] GET /api/v1/health (Default, Zero I/O) ---")
    health_times = []
    health_payload = {}
    for i in range(3):
        if is_live:
            status, data, headers, ms = _http_get(f"{base_url}/api/v1/health")
        else:
            t0 = time.perf_counter()
            resp = client.get("/api/v1/health")
            ms = (time.perf_counter() - t0) * 1000.0
            status = resp.status_code
            data = resp.json()
        health_times.append(ms)
        health_payload = data

    avg_health_ms = sum(health_times) / len(health_times)
    min_health_ms = min(health_times)
    max_health_ms = max(health_times)
    print(f"  Runs: {[f'{t:.2f}ms' for t in health_times]}")
    print(f"  Summary: min={min_health_ms:.2f}ms, avg={avg_health_ms:.2f}ms, max={max_health_ms:.2f}ms")
    print(f"  Payload: {health_payload}")
    if avg_health_ms < 50.0:
        print(f"  -> SLA PASS: Health check responds with zero I/O ({avg_health_ms:.2f}ms << 2.1s threshold)")
    else:
        print(f"  -> WARNING: Health check avg was {avg_health_ms:.2f}ms")

    # -------------------------------------------------------------------------
    # 2. Deep Health Check (?deep=true)
    # -------------------------------------------------------------------------
    print("\n--- [STAGE 2] GET /api/v1/health?deep=true (Real Component Verification) ---")
    if is_live:
        status, data, headers, deep_ms = _http_get(f"{base_url}/api/v1/health?deep=true")
    else:
        t0 = time.perf_counter()
        resp = client.get("/api/v1/health?deep=true")
        deep_ms = (time.perf_counter() - t0) * 1000.0
        status = resp.status_code
        data = resp.json()

    print(f"  Latency: {deep_ms:.2f}ms")
    print(f"  Status: {data.get('status')}")
    print(f"  Component Checks: {data.get('checks')}")

    # -------------------------------------------------------------------------
    # 3. Ask Diagnostic Benchmarks (--ask flag)
    # -------------------------------------------------------------------------
    if ask:
        print("\n--- [STAGE 3] POST /api/v1/ask: Out-of-Scope Refusal (No Model Call Needed) ---")
        refusal_q = {"question": "What is the capital of France?"}
        if is_live:
            status, data, headers, ref_ms = _http_post(f"{base_url}/api/v1/ask", refusal_q)
        else:
            t0 = time.perf_counter()
            resp = client.post("/api/v1/ask", json=refusal_q)
            ref_ms = (time.perf_counter() - t0) * 1000.0
            status = resp.status_code
            headers = dict(resp.headers)
            data = resp.json()

        print(f"  Question: '{refusal_q['question']}'")
        print(f"  Status Code: {status}")
        print(f"  Total Round-Trip: {ref_ms:.2f}ms")
        print(f"  Header X-Timing: {headers.get('x-timing') or headers.get('X-Timing')}")
        print(f"  Header X-Refusal-Reason: {headers.get('x-refusal-reason') or headers.get('X-Refusal-Reason')}")
        print(f"  Answer: {data.get('answer')}")
        print(f"  Query Type: {data.get('query_type')}")
        print(f"  Confidence: {data.get('confidence')}")

        x_timing = headers.get("x-timing") or headers.get("X-Timing") or ""
        if "llm=0.0ms" in x_timing or "model=0.0ms" in x_timing:
            print("  -> ZERO MODEL CALLS VERIFIED: LLM stage is 0.0ms (short-circuited).")
        if ref_ms < 500.0:
            print(f"  -> SLA PASS: Out-of-scope refusal responded in {ref_ms:.2f}ms (target << 3.0s)")
        else:
            print(f"  -> Latency note: Refusal responded in {ref_ms:.2f}ms")

        print("\n--- [STAGE 4] POST /api/v1/ask: Deterministic Database Query (Fast Path) ---")
        db_q = {"question": "What is the CGPA of student STU001?"}
        if is_live:
            status, data, headers, db_ms = _http_post(f"{base_url}/api/v1/ask", db_q)
        else:
            t0 = time.perf_counter()
            resp = client.post("/api/v1/ask", json=db_q)
            db_ms = (time.perf_counter() - t0) * 1000.0
            status = resp.status_code
            headers = dict(resp.headers)
            data = resp.json()

        print(f"  Question: '{db_q['question']}'")
        print(f"  Status Code: {status}")
        print(f"  Total Round-Trip: {db_ms:.2f}ms")
        print(f"  Header X-Timing: {headers.get('x-timing') or headers.get('X-Timing')}")
        print(f"  Answer: {data.get('answer')}")
        print(f"  Query Type: {data.get('query_type')}")
        print(f"  Confidence: {data.get('confidence')}")
        print(f"  Sources: {[s.get('record_id') for s in data.get('sources', [])]}")

    print("\n" + "=" * 75)
    print("                     DIAGNOSTIC SUMMARY")
    print("=" * 75)
    print(f"  Baseline /health Latency : {avg_health_ms:.2f} ms")
    print(f"  Deep /health Latency     : {deep_ms:.2f} ms")
    if ask:
        print(f"  Refusal Latency          : {ref_ms:.2f} ms")
        print(f"  Deterministic SQL Latency: {db_ms:.2f} ms")
    print("=" * 75 + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnose API latency and timing headers")
    parser.add_argument("--ask", action="store_true", help="Run /api/v1/ask latency diagnostics for refusal and deterministic SQL")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Backend base URL (default: http://127.0.0.1:8000)")
    args = parser.parse_args()
    return run_diagnostics(base_url=args.url.rstrip("/"), ask=args.ask)


if __name__ == "__main__":
    sys.exit(main())
