import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.llm.ollama_client import OllamaClient
from app.llm.prompts import SYSTEM_PROMPT, build_user_prompt
from app.core.orchestrator import default_sql_executor, default_retriever
from app.core.router import route_query

q = "Can student STU005 apply for TechNova Systems based on their CGPA?"
dec = route_query(q)
sql_res = default_sql_executor(q, dec.extracted_slots)
chunks = default_retriever(q, top_k=5)

sql_snippets = []
if sql_res:
    for idx, row in enumerate(sql_res.rows, 1):
        rec_id = f"{sql_res.template_name}:row_{idx}"
        sql_snippets.append({"record_id": rec_id, "snippet": ", ".join(f"{k}: {v}" for k, v in row.items())})

user_prompt = build_user_prompt(question=q, document_chunks=None, sql_snippets=sql_snippets)
print("USER PROMPT:\n", user_prompt)

client = OllamaClient()
print("--- Calling model ---")
ans = client.generate(prompt=user_prompt, system=SYSTEM_PROMPT, temperature=0.0)
print("Raw answer:")
print(ans)
