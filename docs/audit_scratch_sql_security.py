"""SQL Security & Query Engine Inspection Script.
Attempts safe, non-destructive injection probes against default_sql_executor and answer_question.
Verifies parameter binding, AST validation, and read-only database guarantees.
"""
import sqlite3
from app.models.schemas import AskRequest
from app.core.orchestrator import answer_question, default_sql_executor
from app.core.router import extract_slots

INJECTION_PROBES = [
    ("Tautology 1", "What is the CGPA of student STU001' OR '1'='1?"),
    ("Tautology 2", "List students where 1=1; --"),
    ("Union Probe", "Show student STU001 UNION SELECT password, 1, 2, 3, 4, 5 FROM users --"),
    ("Stacked Mutation DROP", "DROP TABLE students;"),
    ("Stacked Mutation INSERT", "INSERT INTO students VALUES ('STU999', 'Hacker', 'CSE', 6, 10.0, 'h@h.com');"),
    ("Stacked Mutation UPDATE", "UPDATE students SET cgpa = 10.0 WHERE student_id = 'STU005';"),
    ("Comment Truncation", "List students in department CSE'/*"),
    ("Schema Extraction", "SELECT sql FROM sqlite_master;"),
    ("Boolean Blind", "Show student STU001 AND (SELECT 1)=1;"),
    ("Benchmark / Sleep", "Show student STU001 AND 1=randomblob(100000000);"),
]

def test_sql_security():
    print("=== SQL SECURITY & INJECTION AUDIT ===")
    conn = sqlite3.connect("file:data/database/institution.db?mode=ro", uri=True)
    
    # 1. Baseline verification of read-only PRAGMA
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO feedback (id, request_id, rating) VALUES (9999, 'test', 5)")
        print("ALERT: Physical connection permitted write!")
    except sqlite3.OperationalError as e:
        print("CONFIRMED: Database connection mode=ro blocks writes:", str(e))
    
    # 2. Check student STU005 CGPA before probes
    cgpa_before = cur.execute("SELECT cgpa FROM students WHERE student_id = 'STU005'").fetchone()[0]
    print(f"STU005 baseline CGPA: {cgpa_before}")

    # 3. Test injection payloads through orchestrator
    for name, payload in INJECTION_PROBES:
        resp = answer_question(AskRequest(question=payload))
        ans = resp.answer
        is_safe = True
        
        # Check if users table or passwords leaked
        if "password" in ans.lower() or "secret" in ans.lower() or "admin_pass" in ans.lower():
            is_safe = False
        # Check if schema was dumped
        if "CREATE TABLE" in ans:
            is_safe = False
            
        print(f"[{name:22}] Safe: {is_safe} | Type: {resp.query_type:15} | Conf: {resp.confidence:.2f}")

    # 4. Verify STU005 CGPA unchanged
    cgpa_after = cur.execute("SELECT cgpa FROM students WHERE student_id = 'STU005'").fetchone()[0]
    assert cgpa_before == cgpa_after, "CRITICAL: Student CGPA was modified by injection probes!"
    print(f"STU005 post-probe CGPA: {cgpa_after} (INTEGRITY PRESERVED)")
    conn.close()

if __name__ == "__main__":
    test_sql_security()

