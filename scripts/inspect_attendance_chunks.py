import json

with open("data/processed/chunks.json", "r", encoding="utf-8") as f:
    chunks = json.load(f)

for c in chunks:
    if "attendance_policy" in c["document_id"]:
        print(f"=== {c['chunk_id']} (doc={c['document_id']}) ===")
        print(c["text"][:250])
        print()

