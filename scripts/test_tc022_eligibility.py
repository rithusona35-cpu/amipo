from app.llm.ollama_client import OllamaClient
from app.llm.prompts import build_user_prompt
from app.core.orchestrator import default_retriever, default_sql_executor
from app.database.query_templates import get_user_context

q = 'Is student STU001 eligible for campus placement drives according to policy?'
ctx = get_user_context('student_aarav')
chunks = default_retriever(q, top_k=5)
sql = default_sql_executor(q, {'student_id': 'STU001'}, user_context=ctx)

prompt_lines = [
    f"=== QUESTION ===\n{q}\n",
    "=== EVIDENCE BUNDLE ===\n",
    "--- RETRIEVED DOCUMENT EVIDENCE ---"
]
for c in chunks:
    prompt_lines.append(f"Evidence ID: [{c.chunk_id}]")
    prompt_lines.append(f"Content: {c.text}\n")

prompt_lines.append("--- DATABASE RECORDS ---")
for s in sql.to_citation_snippets():
    prompt_lines.append(f"Evidence ID: [{s['record_id']}]")
    prompt_lines.append(f"Data: {s['snippet']}\n")

prompt_lines.append("""=== RESPONSE INSTRUCTIONS ===
Synthesize the answer grounded strictly in the evidence above.
For student eligibility: Compare the student's recorded CGPA (or attendance) against the policy requirement. State their verified metrics (e.g. CGPA 9.4 meets the 6.5 threshold).
Every factual claim must cite its exact Evidence ID in brackets like [record_id].
Example: STU001 has a CGPA of 9.4 [student_by_id:row_1].
Do not write the words 'Evidence ID:' inside the bracket, only the ID itself.
If the evidence is missing or insufficient to answer, you must respond ONLY with: "I could not find sufficient information in the available institutional data."
""")

prompt = "\n".join(prompt_lines)
client = OllamaClient()
ans = client.generate(prompt=prompt)
print("ANS:\n", ans)
