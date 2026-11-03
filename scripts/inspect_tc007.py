import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import default_retriever
from app.llm.prompts import build_user_prompt

q = "What package defines a Tier 1 dream company in the campus placement guidelines?"
chunks = default_retriever(q, top_k=5)
print("Chunks retrieved:", len(chunks))
for c in chunks:
    print(f"[{c.document_id}:{c.chunk_id}] score={c.score} section={c.section}")
    print("  text:", c.text)

prompt = build_user_prompt(question=q, document_chunks=chunks)
from app.llm.ollama_client import OllamaClient
from app.llm.prompts import SYSTEM_PROMPT
client = OllamaClient()
ans = client.generate(prompt=prompt, system=SYSTEM_PROMPT, temperature=0.0)
print("=== MODEL OUTPUT ===")
print(ans)
