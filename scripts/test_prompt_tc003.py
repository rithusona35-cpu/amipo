from app.llm.ollama_client import OllamaClient
from app.core.orchestrator import default_retriever

q = 'What is the fee and procedure for examination answer sheet re-evaluation?'
chunks = default_retriever(q, top_k=5)

chunk = chunks[0]
prompt = f"""=== QUESTION ===
{q}

=== EVIDENCE BUNDLE ===
--- RETRIEVED DOCUMENT EVIDENCE ---
Evidence ID: [{chunk.chunk_id}]
Source: exam_policy.txt | Section: None | Page: 1
Content: {chunk.text}

=== RESPONSE INSTRUCTIONS ===
Synthesize the answer grounded strictly in the evidence above.
Every factual claim must cite its exact Evidence ID in brackets like [record_id].
Do not write the words 'Evidence ID:' inside the bracket, only the ID itself.
If the evidence is missing or insufficient to answer, you must respond ONLY with: "I could not find sufficient information in the available institutional data."
"""

client = OllamaClient()
ans = client.generate(prompt=prompt)
print("ANSWER:\n", ans)
