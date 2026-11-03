import csv

with open('evaluation/results/manual_review_20261018_225552_a0f6dd0.csv', newline='', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    count = 0
    for row in reader:
        reasons = row.get('review_reasons', '')
        if 'refusal' in reasons.lower() or 'missing_expected' in reasons.lower():
            count += 1
            print(f"[{count}] {row.get('id')} ({row.get('category')})")
            print(f"    Q: {row.get('question')}")
            print(f"    Reasons: {reasons}")
            print(f"    Expected: {row.get('expected_contains')}")
            print(f"    Answer: {row.get('answer')[:120]}")
            print()
