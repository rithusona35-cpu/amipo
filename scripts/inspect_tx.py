import json

with open("evaluation/transcript_regression_cases.json", encoding="utf-8") as f:
    data = json.load(f)

cases = data.get("cases", data)
print(f"Total cases: {len(cases)}")
for c in cases:
    print(f"{c['id']}: {c['question']} | user: {c.get('user_id')} | cat: {c.get('category')} | refuse: {c.get('should_refuse')}")

