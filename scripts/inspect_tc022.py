import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from app.core.orchestrator import default_retriever, default_sql_executor
from app.core.router import route_query
from app.llm.prompts import build_user_prompt

q = "Is student STU001 eligible for Tier 1 campus placement companies according to policy?"
dec = route_query(q)
print("Slots:", dec.extracted_slots)
sql_res = default_sql_executor(q, dec.extracted_slots)
print("SQL rows:", sql_res.row_count if sql_res else 0)
if sql_res:
    for row in sql_res.rows:
        print("  SQL row:", row)

chunks = default_retriever(q, top_k=6)
print("Chunks:")
for c in chunks:
    print(f"  {c.chunk_id}: {c.text[:120]}...")
