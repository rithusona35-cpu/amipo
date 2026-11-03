import json
from pathlib import Path
import re
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Load chunks map
with open("data/processed/chunks.json", "r", encoding="utf-8") as f:
    chunks_list = json.load(f)
chunks_map = {c["chunk_id"]: c for c in chunks_list}

with open("evaluation/test_cases.json", "r", encoding="utf-8") as f:
    test_cases = json.load(f)

print("=" * 80)
print("AUDIT OF POTENTIALLY STALE OR MISASSIGNED EXPECTED SOURCE IDs")
print("=" * 80)

doc_cases = [c for c in test_cases if any("_p" in s and "_c" in s for s in c.get("expected_source_record_ids", []))]

for tc in doc_cases:
    cid = tc["id"]
    cat = tc.get("category", "")
    q = tc["question"]
    exp_ids = tc.get("expected_source_record_ids", [])
    doc_exp_ids = [s for s in exp_ids if "_p" in s and "_c" in s]

    for eid in doc_exp_ids:
        chunk = chunks_map.get(eid)
        chunk_text = chunk["text"][:150].replace("\n", " ") if chunk else "MISSING FROM CHUNKS!"
        
        # Check specific known discrepancies
        issue = None
        suggested = None
        suggested_text = None

        # 1. Attendance Policy 2024 vs 2026
        if eid == "attendance_policy_p1_c1" and ("minimum attendance" in q.lower() or "exam" in q.lower()):
            if "attendance_policy_2026_p1_c1" in chunks_map:
                issue = "Superseded by 2026 amendment (70% in 2026 vs 75% in 2024)"
                suggested = "attendance_policy_2026_p1_c1"
                suggested_text = chunks_map[suggested]["text"][:150].replace("\n", " ")
        elif eid == "attendance_policy_p1_c2" and ("condonation" in q.lower()):
            if "attendance_policy_2026_p1_c2" in chunks_map:
                issue = "Superseded by 2026 amendment (condonation 60-69% in 2026 vs 65-74% in 2024, fee INR 2000 vs 1500)"
                suggested = "attendance_policy_2026_p1_c2"
                suggested_text = chunks_map[suggested]["text"][:150].replace("\n", " ")

        # 2. Placement Policy: One student one job (c3) vs Salary tiers (c2)
        elif "one student" in q.lower() or "1 student" in q.lower():
            if eid == "placement_policy_p1_c2":
                issue = "Wrong chunk: placement_policy_p1_c2 is 'Salary Tiers'. 'One Student One Job' rule is in placement_policy_p1_c3 and c4"
                suggested = "placement_policy_p1_c3"
                suggested_text = chunks_map[suggested]["text"][:150].replace("\n", " ")
        elif "tier 1" in q.lower() and "dream" in q.lower():
            if eid == "placement_policy_p1_c3":
                issue = "Wrong chunk: placement_policy_p1_c3 is 'One Student One Job'. 'Salary Tiers / Dream Company' definition is in placement_policy_p1_c2"
                suggested = "placement_policy_p1_c2"
                suggested_text = chunks_map[suggested]["text"][:150].replace("\n", " ")

        # 3. Exam policy: Re-eval fee (c3) vs Malpractice (c4)
        elif ("re-eval" in q.lower() or "rechecking" in q.lower() or "challenge" in q.lower() or "re-evaluation" in q.lower()) and "fee" in q.lower():
            if eid == "exam_policy_p1_c4":
                issue = "Wrong chunk: exam_policy_p1_c4 is 'Malpractice under M-14'. Re-evaluation fee INR 500 is in exam_policy_p1_c3"
                suggested = "exam_policy_p1_c3"
                suggested_text = chunks_map[suggested]["text"][:150].replace("\n", " ")

        # 4. Exam policy: Theory pass marks (c2) vs Evaluation structure (c1)
        elif "pass mark" in q.lower() or "passing" in q.lower() or "score required to pass" in q.lower():
            if eid == "exam_policy_p1_c1":
                issue = "Wrong chunk: exam_policy_p1_c1 is 'Evaluation Structure (40% internal / 60% end-sem)'. Passing standard (min 35% in end-sem, 40% aggregate) is in exam_policy_p1_c2"
                suggested = "exam_policy_p1_c2"
                suggested_text = chunks_map[suggested]["text"][:150].replace("\n", " ")

        if issue:
            print(f"\n[Case {cid}] ({cat})")
            print(f"  Question        : \"{q}\"")
            print(f"  Current Expected: {eid}")
            print(f"  Current Text    : {chunk_text}")
            print(f"  Issue           : {issue}")
            print(f"  Suggested New ID: {suggested}")
            print(f"  Suggested Text  : {suggested_text}")

print("\n" + "=" * 80)

