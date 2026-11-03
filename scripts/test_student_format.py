from app.llm.ollama_client import OllamaClient

prompt = """=== QUESTION ===
List all students in Computer Science with a CGPA above 9.0.

=== EVIDENCE BUNDLE ===

--- DATABASE RECORDS ---
Evidence ID: [students_by_cgpa_threshold:row_1]
Data: Student STU001 (Aarav Sharma), Department: Computer Science, Semester: 6, CGPA: 9.4, Email: aarav.sharma@institution.edu

Evidence ID: [students_by_cgpa_threshold:row_2]
Data: Student STU004 (Ananya Iyer), Department: Computer Science, Semester: 6, CGPA: 9.1, Email: ananya.iyer@institution.edu

=== RESPONSE INSTRUCTIONS ===
Synthesize the answer grounded strictly in the evidence above.
Every factual claim must cite its exact Evidence ID in brackets like [record_id].
Example: STU001 has a CGPA of 9.4 [student_by_id:row_1].
Do not write the words 'Evidence ID:' inside the bracket, only the ID itself.
If the evidence is missing or insufficient to answer, you must respond ONLY with: "I could not find sufficient information in the available institutional data."
"""

client = OllamaClient()
ans = client.generate(prompt=prompt)
print("ANS:\n", ans)
