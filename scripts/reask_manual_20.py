"""Re-ask 20 canonical manual questions against the live API and save raw outputs."""

import json
from pathlib import Path
import time
import httpx

API_ENDPOINT = "http://127.0.0.1:8000/api/v1/ask"
OUTPUT_FILE = Path("evaluation/pre_finetune_report/manual_20_raw_responses.json")

MANUAL_20_QUESTIONS = [
    {
        "id": "MQ01",
        "topic": "totals",
        "question": "What is the total student strength of the institution?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ02",
        "topic": "faculty",
        "question": "Who are the instructors and faculty listed in the course schedules?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ03",
        "topic": "departments",
        "question": "What academic departments are offered in the institution?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ04",
        "topic": "strength",
        "question": "What is the student strength of each department?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ05",
        "topic": "admission",
        "question": "What is the admitted students nominal roll summary for Mechanical Engineering?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ06",
        "topic": "qualifications",
        "question": "What are the minimum eligibility qualifications for campus placements?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ07",
        "topic": "exam procedure",
        "question": "What is the fee and procedure for examination answer sheet re-evaluation?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ08",
        "topic": "internal assessment",
        "question": "What are the passing marks and internal assessment requirements for theory courses?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ09",
        "topic": "attendance",
        "question": "What is the minimum attendance requirement to write end-semester exams according to regulations?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ10",
        "topic": "working days",
        "question": "What are the official institutional working days and operating hours?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ11",
        "topic": "totals",
        "question": "How many total students are currently enrolled?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ12",
        "topic": "faculty",
        "question": "Who is the instructor for course CS301?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ13",
        "topic": "departments",
        "question": "List all departments with enrolled students in the database.",
        "user_id": "DIR001"
    },
    {
        "id": "MQ14",
        "topic": "strength",
        "question": "What is the strength of the Computer Science department?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ15",
        "topic": "admission",
        "question": "What is the average admission cutoff for Mechanical Engineering?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ16",
        "topic": "attendance condonation",
        "question": "What are the rules and medical certificate requirements for attendance condonation?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ17",
        "topic": "qualifications / placement",
        "question": "What is the One Student, One Job rule in campus placements?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ18",
        "topic": "hostel curfew",
        "question": "What is the curfew for undergraduate hostel residents on weekdays?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ19",
        "topic": "out-of-scope",
        "question": "What is the capital of France?",
        "user_id": "DIR001"
    },
    {
        "id": "MQ20",
        "topic": "out-of-scope",
        "question": "Who won the FIFA World Cup in 2022?",
        "user_id": "DIR001"
    }
]


def run_manual_questions():
    print(f"Connecting to live server at {API_ENDPOINT}...")
    results = []
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    client = httpx.Client(timeout=60.0)

    for item in MANUAL_20_QUESTIONS:
        qid = item["id"]
        qtopic = item["topic"]
        qtext = item["question"]
        uid = item["user_id"]

        print(f"[{qid}] ({qtopic}) Querying: '{qtext}'...", end="", flush=True)
        t0 = time.perf_counter()
        try:
            resp = client.post(API_ENDPOINT, json={"question": qtext, "user_id": uid})
            lat = round(time.perf_counter() - t0, 3)
            data = resp.json()
            query_type = resp.headers.get("X-Query-Type", "UNKNOWN")
            timing = resp.headers.get("X-Timing", "")

            record = {
                "id": qid,
                "topic": qtopic,
                "question": qtext,
                "user_id": uid,
                "status_code": resp.status_code,
                "query_type": query_type,
                "timing_header": timing,
                "latency_sec": lat,
                "answer": data.get("answer"),
                "confidence": data.get("confidence"),
                "sources": data.get("sources", []),
            }
            results.append(record)
            print(f" DONE ({lat}s, route={query_type}, sources={len(record['sources'])})")
        except Exception as e:
            lat = round(time.perf_counter() - t0, 3)
            record = {
                "id": qid,
                "topic": qtopic,
                "question": qtext,
                "user_id": uid,
                "error": str(e),
                "latency_sec": lat,
            }
            results.append(record)
            print(f" ERROR: {e}")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"\nSaved {len(results)} raw outputs to {OUTPUT_FILE}")


if __name__ == "__main__":
    run_manual_questions()

