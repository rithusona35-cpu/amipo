import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import default_sql_executor, default_retriever, answer_question
from app.core.router import route_query
from app.models.schemas import AskRequest

q = "Can student STU003 apply for CoreMech Dynamics based on their CGPA?"
dec = route_query(q)
print("Dec:", dec.query_type, dec.extracted_slots)
sql_res = default_sql_executor(q, dec.extracted_slots)
print("SQL rows:", sql_res.row_count if sql_res else 0)
if sql_res:
    print(sql_res.rows)

ans = answer_question(AskRequest(question=q, user_id="staff_user"))
print("Answer:", ans.answer)
print("Sources:", [s.record_id for s in ans.sources])
