import sys
sys.path.insert(0, '.')
import json
from app.models.schemas import AskRequest
from app.core.orchestrator import answer_question

queries = [
    ("exactly 8.0", "Find students whose CGPA is exactly 8.0.", 0),
    ("above 8.0", "Find students whose CGPA is above 8.0.", 9),
    ("at least 8.0", "Find students whose CGPA is at least 8.0.", 9),
    ("below 8.0", "Find students whose CGPA is below 8.0.", 7),
    ("at most 8.0", "Find students whose CGPA is at most 8.0.", 7),
    ("above 7.99", "Find students whose CGPA is above 7.99.", 9),
    ("below 7.99", "Find students whose CGPA is below 7.99.", 7),
    ("above 8.01", "Find students whose CGPA is above 8.01.", 9),
    ("below 8.01", "Find students whose CGPA is below 8.01.", 7),
]

results = []
for label, q, expected_count in queries:
    resp = answer_question(AskRequest(question=q, user_id="admin_user"))
    ans = resp.answer
    qtype = resp.query_type
    conf = resp.confidence
    sources = [s.record_id for s in resp.sources]
    
    # Extract student count from answer
    # "Found X students" or "0 of 16 rows matched" or "No matching records found"
    import re
    match_count = None
    if "0 of 16 rows matched" in ans or "No matching records found" in ans:
        match_count = 0
    else:
        m = re.search(r"Found\s+(\d+)\s+students", ans)
        if m:
            match_count = int(m.group(1))
        else:
            # count STU occurrences
            stu_matches = re.findall(r"STU\d{3}", ans)
            match_count = len(set(stu_matches))

    passed = (match_count == expected_count)
    results.append({
        "label": label,
        "query": q,
        "expected_count": expected_count,
        "actual_count": match_count,
        "passed": passed,
        "query_type": qtype,
        "confidence": conf,
        "sources": sources,
        "answer_snippet": ans[:200].replace("\n", " ")
    })
    print(f"[{label:12}] Expected: {expected_count:2} | Actual: {match_count:2} | Passed: {passed} | Type: {qtype} | Conf: {conf:.2f}")

with open("docs/audit_scratch_section1_results.json", "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2)

