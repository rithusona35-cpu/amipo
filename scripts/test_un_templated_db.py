"""Demonstrates and benchmarks guarded NL-to-SQL fallback on novel, un-templated database questions.

Compares:
1. Without fallback (NL_TO_SQL_ENABLED=false) -> returns standard refusal sentence
2. With fallback (NL_TO_SQL_ENABLED=true) -> schema links to v_*, AST validates, executes mode=ro, returns grounded answer
"""

import os
import sys
import json
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from app.core.config import settings

UN_TEMPLATED_QUESTIONS = [
    {
        "id": "UN_TMPL_01",
        "question": "What is the email address of student STU002?",
        "expected_fact": "diya.patel@institution.edu",
        "expected_view": "v_students",
    },
    {
        "id": "UN_TMPL_02",
        "question": "Which recruiting companies offer the role of Software Engineer?",
        "expected_fact": "TechNova",
        "expected_view": "v_companies",
    },
    {
        "id": "UN_TMPL_03",
        "question": "What is the room assigned for course CS101 on Monday?",
        "expected_fact": "LH-101",
        "expected_view": "v_schedules",
    },
    {
        "id": "UN_TMPL_04",
        "question": "What is the total number of classes conducted in course EC301 for student STU009?",
        "expected_fact": "40",
        "expected_view": "v_attendance",
    },
    {
        "id": "UN_TMPL_05",
        "question": "List admitted students under the Management Quota seat type in nominal roll.",
        "expected_fact": "STU_2026_002",
        "expected_view": "v_admitted_students",
    },
]


def test_comparison():
    print("=" * 70)
    print("STEP C7: NOVEL / UN-TEMPLATED DATABASE QUERY ACCURACY COMPARISON")
    print("=" * 70)

    url = "http://127.0.0.1:8000/api/v1/ask"
    headers = {"Content-Type": "application/json"}

    results_without = []
    results_with = []

    # 1. Without Fallback
    print("\n--- 1. Testing WITHOUT Fallback (Templates Only) ---")
    os.environ["NL_TO_SQL_ENABLED"] = "false"
    for item in UN_TEMPLATED_QUESTIONS:
        payload = {"question": item["question"], "user_id": "staff_user"}
        r = httpx.post(url, json=payload, headers={"X-Disable-Fallback": "1", **headers}, timeout=30.0)
        ans = r.json().get("answer", "")
        has_fact = item["expected_fact"].lower() in ans.lower()
        results_without.append({"id": item["id"], "has_fact": has_fact, "answer": ans})
        print(f"[{item['id']}] Fact present: {has_fact} | Answer snippet: {ans[:70]}...")

    # 2. With Guarded Fallback
    print("\n--- 2. Testing WITH Guarded Fallback (NL-to-SQL on v_*) ---")
    os.environ["NL_TO_SQL_ENABLED"] = "true"
    for item in UN_TEMPLATED_QUESTIONS:
        payload = {"question": item["question"], "user_id": "staff_user"}
        r = httpx.post(url, json=payload, headers=headers, timeout=30.0)
        resp = r.json()
        ans = resp.get("answer", "")
        sources = resp.get("sources", [])
        has_fact = item["expected_fact"].lower() in ans.lower()
        has_citation = any("nl_to_sql" in s.get("record_id", "") for s in sources)
        results_with.append({"id": item["id"], "has_fact": has_fact, "has_citation": has_citation, "answer": ans})
        print(f"[{item['id']}] Fact present: {has_fact} | Has NL-to-SQL citation: {has_citation} | Answer: {ans[:70]}...")

    acc_without = sum(1 for r in results_without if r["has_fact"]) / len(UN_TEMPLATED_QUESTIONS)
    acc_with = sum(1 for r in results_with if r["has_fact"]) / len(UN_TEMPLATED_QUESTIONS)

    print("\n" + "=" * 70)
    print(f"Accuracy on Un-templated Database Queries:")
    print(f"  - Without Fallback: {acc_without * 100:.1f}% ({sum(1 for r in results_without if r['has_fact'])}/{len(UN_TEMPLATED_QUESTIONS)})")
    print(f"  - With Fallback:    {acc_with * 100:.1f}% ({sum(1 for r in results_with if r['has_fact'])}/{len(UN_TEMPLATED_QUESTIONS)})")
    print("=" * 70)


if __name__ == "__main__":
    test_comparison()
