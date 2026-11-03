import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.orchestrator import answer_question
from app.models.schemas import AskRequest

for q in [
    "What package defines a Tier 1 dream company in the campus placement guidelines?",
    "What are the rules regarding visitor hours in university hostels?",
]:
    print("--- Q:", q)
    ans = answer_question(AskRequest(question=q, user_id="student_aarav"))
    print("Answer:", ans.answer)
    print("Sources:", [s.record_id for s in ans.sources])
