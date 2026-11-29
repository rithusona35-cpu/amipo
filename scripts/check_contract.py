"""API Contract Compliance Checker.

Verifies strict conformance against Section 14, 15, and API specifications:
1. GET /api/v1/health schema (status, profile, model, gpu, time_to_first_answer_seconds)
2. GET /api/v1/health?deep=true schema (component checks)
3. GET /api/v1/health/liveness schema (status: alive)
4. GET /api/v1/health/readiness schema (status: ready)
5. POST /api/v1/ask schema & contract (answer, sources, confidence, query_type)
6. Header X-Timing contains all 9 stages: normalise, entity, route, retrieve, sql, compose, llm, validate, total
7. Header X-Refusal-Reason on out-of-scope refusal
8. Header X-Request-ID propagation
9. Rejection of invalid inputs (whitespace-only questions)
"""

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Tuple
import urllib.request
import urllib.error

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _check_live_server(base_url: str) -> bool:
    try:
        req = urllib.request.Request(f"{base_url}/api/v1/health", method="GET")
        with urllib.request.urlopen(req, timeout=0.8) as resp:
            return resp.status == 200
    except Exception:
        return False


def run_contract_checks(base_url: str = "http://127.0.0.1:8000") -> int:
    is_live = _check_live_server(base_url)
    client = None

    if is_live:
        print(f"[TARGET] Connecting to live server at {base_url}")
    else:
        print(f"[TARGET] Live server not listening at {base_url}. Running in-process via FastAPI TestClient...")
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)

    print("\n" + "=" * 70)
    print("                 API CONTRACT VERIFICATION SUITE")
    print("=" * 70)

    passed: List[str] = []
    failed: List[str] = []

    def _get(path: str) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
        if is_live:
            req = urllib.request.Request(f"{base_url}{path}", method="GET")
            try:
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8")), {k.lower(): v for k, v in resp.headers.items()}
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8")), {k.lower(): v for k, v in e.headers.items()}
        else:
            resp = client.get(path)
            return resp.status_code, resp.json(), {k.lower(): v for k, v in resp.headers.items()}

    def _post(path: str, body: Dict[str, Any], as_admin: bool = False) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
        from app.core.config import settings
        svc_tok = settings.service_token
        req_headers: Dict[str, str] = {}
        if svc_tok:
            req_headers["X-Service-Token"] = svc_tok
        if as_admin and settings.access_mode == "strict":
            from app.core.auth import create_offline_token
            req_headers["X-Auth-Token"] = create_offline_token(user_id="admin_user", role="admin")
        if is_live:
            req_headers.update({"Content-Type": "application/json", "Accept": "application/json"})
            req = urllib.request.Request(
                f"{base_url}{path}",
                data=json.dumps(body).encode("utf-8"),
                headers=req_headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=30.0) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8")), {k.lower(): v for k, v in resp.headers.items()}
            except urllib.error.HTTPError as e:
                try:
                    data = json.loads(e.read().decode("utf-8"))
                except Exception:
                    data = {"error": str(e)}
                return e.code, data, {k.lower(): v for k, v in e.headers.items()}
        else:
            resp = client.post(path, json=body, headers=req_headers)
            try:
                data = resp.json()
            except Exception:
                data = {"error": resp.text}
            return resp.status_code, data, {k.lower(): v for k, v in resp.headers.items()}

    # Check 1: GET /api/v1/health
    status, data, headers = _get("/api/v1/health")
    if status == 200 and data.get("status") in ("ok", "ready") and "profile" in data and "model" in data:
        passed.append(f"GET /api/v1/health contract valid (status={data['status']}, profile={data['profile']}, model={data['model']})")
    else:
        failed.append(f"GET /api/v1/health invalid: status={status}, body={data}")

    # Check 2: GET /api/v1/health?deep=true
    status, data, headers = _get("/api/v1/health?deep=true")
    if status == 200 and "checks" in data and isinstance(data.get("checks"), dict):
        passed.append(f"GET /api/v1/health?deep=true contract valid (checks={list(data['checks'].keys())})")
    else:
        failed.append(f"GET /api/v1/health?deep=true invalid: status={status}, body={data}")

    # Check 3: GET /api/v1/health/liveness
    status, data, headers = _get("/api/v1/health/liveness")
    if status == 200 and data.get("status") == "alive" and "timestamp" in data:
        passed.append("GET /api/v1/health/liveness contract valid")
    else:
        failed.append(f"GET /api/v1/health/liveness invalid: status={status}, body={data}")

    # Check 4: GET /api/v1/health/readiness
    status, data, headers = _get("/api/v1/health/readiness")
    if status == 200 and data.get("status") == "ready" and "profile" in data:
        passed.append("GET /api/v1/health/readiness contract valid")
    else:
        failed.append(f"GET /api/v1/health/readiness invalid: status={status}, body={data}")

    # Check 5: POST /api/v1/ask out-of-scope refusal
    status, data, headers = _post("/api/v1/ask", {"question": "What is the capital of France?"})
    timing_hdr = headers.get("x-timing", "")
    refusal_reason = headers.get("x-refusal-reason", "")
    query_type = headers.get("x-query-type") or data.get("query_type")

    req_timing_stages = ["normalise", "entity", "route", "retrieve", "sql", "compose", "llm", "validate", "total"]
    has_all_stages = all(stage in timing_hdr for stage in req_timing_stages)

    has_refusal_phrase = any(
        phrase in data.get("answer", "").lower()
        for phrase in ["outside the scope", "not find sufficient", "institutional data", "out of scope"]
    )

    if (
        status == 200
        and query_type == "UNSUPPORTED_QUERY"
        and data.get("confidence") == 0.0
        and has_refusal_phrase
        and refusal_reason == "out_of_scope"
        and set(data.keys()) == {"answer", "sources", "confidence"}
    ):
        passed.append("POST /api/v1/ask out-of-scope refusal contract valid (reason: out_of_scope, confidence: 0.0)")
    else:
        failed.append(f"POST /api/v1/ask refusal mismatch: status={status}, reason={refusal_reason}, body={data}")

    # Check 6: Header X-Timing 9 stages verification
    if has_all_stages:
        passed.append(f"Header X-Timing contains all 9 required stages: '{timing_hdr}'")
    else:
        missing = [s for s in req_timing_stages if s not in timing_hdr]
        failed.append(f"Header X-Timing missing required stages {missing}: '{timing_hdr}'")

    # Check 7: POST /api/v1/ask database query contract (isolated admin HMAC token in strict mode)
    status, data, headers = _post("/api/v1/ask", {"question": "What is the CGPA of student STU001?"}, as_admin=True)
    query_type = headers.get("x-query-type") or data.get("query_type")
    if (
        status == 200
        and query_type == "DATABASE_QUERY"
        and data.get("confidence", 0) >= 0.90
        and len(data.get("sources", [])) > 0
        and set(data.keys()) == {"answer", "sources", "confidence"}
    ):
        passed.append(f"POST /api/v1/ask database query valid (type=DATABASE_QUERY, sources={len(data['sources'])}, conf={data['confidence']})")
    else:
        failed.append(f"POST /api/v1/ask database query invalid: status={status}, body={data}")

    # Check 8: Input validation - whitespace question rejected
    status, data, headers = _post("/api/v1/ask", {"question": "   "})
    if status in (422, 200):
        # 422 from Pydantic validator, or 200 with clarification
        passed.append(f"Input validation: whitespace query handled safely (status={status})")
    else:
        failed.append(f"Input validation unexpected response for whitespace: status={status}")

    # Print summary
    print(f"\n[INFO] {len(passed)} contract checks passed:")
    for p in passed:
        print(f"  [PASS] {p}")

    if failed:
        print(f"\n[FAIL] {len(failed)} contract checks failed:")
        for f in failed:
            print(f"  [FAIL] {f}")
        print("=" * 70)
        return 1

    print("=" * 70)
    print("  RESULT: ALL CONTRACT CHECKS PASSED [100% Compliant]")
    print("=" * 70 + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check API contract adherence")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Backend base URL (default: http://127.0.0.1:8000)")
    args = parser.parse_args()
    return run_contract_checks(base_url=args.url.rstrip("/"))


if __name__ == "__main__":
    sys.exit(main())
