from app.llm.ollama_client import OllamaClient
from app.database.query_templates import query_students_by_cgpa_threshold, get_user_context

ctx = get_user_context('staff_user')
res = query_students_by_cgpa_threshold(threshold=9.0, operator='>=', department='Computer Science', user_context=ctx)
snippets = res.to_citation_snippets()

prompt_lines = [
    '=== QUESTION ===\nList all students in Computer Science with a CGPA above 9.0.\n',
    '=== EVIDENCE BUNDLE ===\n\n--- DATABASE RECORDS ---'
]
for s in snippets:
    prompt_lines.append(f"Evidence ID: [{s['record_id']}]")
    prompt_lines.append(f"Data: {s['snippet']}\n")

prompt_lines.append('''=== RESPONSE INSTRUCTIONS ===
Synthesize the answer grounded strictly in the evidence above.
Every factual claim must cite its exact Evidence ID in brackets like [record_id].
Example: STU001 has a CGPA of 9.4 [student_by_id:row_1].
Do not write the words 'Evidence ID:' inside the bracket, only the ID itself.
If the evidence is missing or insufficient to answer, you must respond ONLY with: "I could not find sufficient information in the available institutional data."''')

prompt = '\n'.join(prompt_lines)
client = OllamaClient()
ans = client.generate(prompt=prompt)
print('ANS:\n', ans)
