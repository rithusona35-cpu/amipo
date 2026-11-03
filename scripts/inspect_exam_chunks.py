import json

with open("data/processed/chunks.json", "r", encoding="utf-8") as f:
    chunks = json.load(f)

for c in chunks:
    if "exam_policy" in c["document_id"]:
        print(f"=== {c['chunk_id']} ===")
        print(c["text"][:300])
        print()

