import json
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import answer_question
from app.grounding.validator import extract_citations
from app.models.schemas import AskRequest

CORPUS_MAP = {}
with open(PROJECT_ROOT / "corpus.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        if line.strip():
            item = json.loads(line)
            CORPUS_MAP[item["record_id"].lower()] = True

with open(PROJECT_ROOT / "evaluation" / "dataset" / "categorized_eval_suite.json", "r", encoding="utf-8") as f:
    suite = json.load(f)

print(f"Checking {len(suite)} test cases for citation validity...")
total_cits = 0
valid_cits = 0

for tc in suite:
    res = answer_question(AskRequest(question=tc["question"]))
    cits = extract_citations(res.answer)
    source_map = {s.record_id.lower(): True for s in res.sources}
    for c in cits:
        total_cits += 1
        c_low = c.lower()
        if c_low in CORPUS_MAP or c_low in source_map:
            valid_cits += 1
        else:
            print(f"[MISMATCH] {tc['id']} ({tc['category']}):")
            print(f"  Question: {tc['question']}")
            print(f"  Invalid citation: '{c}'")
            print(f"  Answer: {res.answer}")
            print(f"  Sources in response: {list(source_map.keys())}")

pct = (valid_cits / total_cits * 100.0) if total_cits else 100.0
print(f"Total citations: {total_cits}, Valid: {valid_cits}, Validity: {pct:.2f}%")
