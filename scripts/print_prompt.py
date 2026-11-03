import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import default_retriever, default_sql_executor
from app.core.router import route_query
from app.llm.prompts import build_user_prompt, SYSTEM_PROMPT

q = "Is student STU001 eligible for Tier 1 campus placement companies according to policy?"
dec = route_query(q)
sql_res = default_sql_executor(q, dec.extracted_slots)
chunks = default_retriever(q, top_k=5)

sql_snippets = []
if sql_res:
    for idx, row in enumerate(sql_res.rows, 1):
        rec_id = f"{sql_res.template_name}:row_{idx}"
        sql_snippets.append({"record_id": rec_id, "snippet": ", ".join(f"{k}: {v}" for k, v in row.items())})

prompt = build_user_prompt(
    question=q,
    document_chunks=chunks,
    sql_snippets=sql_snippets,
)
print("=== USER PROMPT ===")
print(prompt)
